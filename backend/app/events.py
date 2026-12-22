"""Event bus. Every event is persisted (the audit log, PRD 13.5) and fanned out to live subscribers
(WebSocket clients on the phone). Subscribers can listen to one task or to everything ("*")."""

from __future__ import annotations

import asyncio
import contextvars
import json
import logging
from collections import defaultdict
from threading import Lock
from typing import Any

from . import db
from .redact import install_log_redaction, redact

log = logging.getLogger("equal.events")
install_log_redaction()
LIVE_ONLY = {"perception.changed"}  # state for the screens that are open now: never stored or logged
TRANSPORT = {"phone.command"}      # delivered to the device as it must execute it; still stored redacted
# The request being worked on. asyncio tasks and worker threads inherit it, so an event published deep inside a tool is
# still attributed to the request that caused it.
current_task: contextvars.ContextVar[str | None] = contextvars.ContextVar("current_task", default=None)


class EventBus:
    def __init__(self) -> None:
        self._subs: dict[str, dict[asyncio.Queue, asyncio.AbstractEventLoop]] = defaultdict(dict)
        self._lock = Lock()

    def subscribe(self, channel: str = "*") -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=1000)
        with self._lock:
            self._subs[channel][q] = asyncio.get_running_loop()
        return q

    def unsubscribe(self, q: asyncio.Queue, channel: str = "*") -> None:
        with self._lock:
            if subscriptions := self._subs.get(channel):
                subscriptions.pop(q, None)
                if not subscriptions:
                    del self._subs[channel]

    def publish(self, type: str, data: dict[str, Any] | None = None, *, task_id: str | None = None,
                agent_id: str | None = None, actor: str = "supervisor", session_id: str | None = None) -> dict:
        task_id = task_id or current_task.get()
        if session_id is None:
            session_id = _session_for(task_id)
        event = {
            "id": db.new_id("evt"),
            "task_id": task_id,
            "agent_id": agent_id,
            "actor": actor,
            "type": type,
            "data": data or {},
            "ts": db.now(),
            "session_id": session_id,
        }
        safe = {**event, "data": redact(event["data"])}
        if type not in TRANSPORT:
            event = safe
        try:
            if type not in LIVE_ONLY:
                db.insert("events", dict(safe))
        except Exception:  # never let auditing take down execution
            log.exception("failed to persist event %s", type)
        with self._lock:
            targets = self._subs.get("*", {}) | self._subs.get(task_id, {})
        try:
            running_loop = asyncio.get_running_loop()
        except RuntimeError:
            running_loop = None
        for queue, loop in targets.items():
            if loop is running_loop:
                self._deliver(queue, event)
            else:
                try:
                    loop.call_soon_threadsafe(self._deliver, queue, event)
                except RuntimeError:
                    self.unsubscribe(queue)
                    if task_id:
                        self.unsubscribe(queue, task_id)
        d = safe["data"]
        if type == "mcp.call":
            log.info("  TOOL  -> %s %s", d.get("tool"), json.dumps(d.get("args") or {}, ensure_ascii=False)[:240])
        elif type == "mcp.result":
            (log.info if d.get("ok") else log.warning)("  TOOL  <- %s %s in %s ms: %s", d.get("tool"), "ok" if d.get("ok") else "FAILED",
                                                       d.get("ms"), str(d.get("result") or "")[:240].replace("\n", " "))
        elif type not in LIVE_ONLY:
            log.info("[%s] %s %s", task_id or "-", type, agent_id or "")
        if type in ("task.completed", "task.failed", "task.cancelled") or (type == "task.status" and str((data or {}).get("status", "")).upper() in ("FAILED", "CANCELLED")):
            from . import turnlog                        # one line per finished request: data/turns.jsonl
            turnlog.write(task_id, type, safe["data"])
        return event

    @staticmethod
    def _deliver(queue: asyncio.Queue, event: dict) -> None:
        try:
            queue.put_nowait(event)
        except asyncio.QueueFull:
            pass  # slow clients can re-sync from the persisted events


_task_session: dict[str, str] = {}


def _session_for(task_id: str | None) -> str | None:
    """Every event belongs to a session (for the trace page): the task's session, else the current one."""
    try:
        if task_id:
            if task_id not in _task_session:
                row = db.get("tasks", "id", task_id)
                if row and row.get("session_id"):
                    _task_session[task_id] = row["session_id"]
            if task_id in _task_session:
                return _task_session[task_id]
        from . import sessions
        s = sessions.current(create=False)
        return s["id"] if s else None
    except Exception:
        return None


bus = EventBus()


def task_events(task_id: str, after_seq: int = 0) -> list[dict]:
    return db.query("SELECT * FROM events WHERE task_id = ? AND seq > ? ORDER BY seq", [task_id, after_seq])
