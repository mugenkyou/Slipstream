"""One conversation, shared across phone and desktop.

A session is the running conversation with Slipstream no matter which device you speak from. Every user/assistant turn
and every tool call is recorded with the device it came from, so a task queued from the phone ("do this on my PC
tonight") carries exactly what was said, and the trace page can replay the whole session."""

from __future__ import annotations

import asyncio
import logging
from threading import RLock

from . import db

IDLE_ROLLOVER_S = 3 * 3600   # a new session starts after 3 hours of silence
_lock = RLock()
log = logging.getLogger("equal.memory")


def current(create: bool = True) -> dict | None:
    with _lock:
        rows = db.query("SELECT * FROM sessions ORDER BY last_active DESC LIMIT 1")
        session = rows[0] if rows else None
        now = db.now()
        if not create or (session and now - session["last_active"] < IDLE_ROLLOVER_S):
            return session
        return db.insert("sessions", {"id": db.new_id("ses"), "started_at": now, "last_active": now,
                                      "devices": [], "title": ""})


def current_id() -> str:
    return current()["id"]  # type: ignore[index]


def touch(device: str | None = None) -> dict:
    with _lock:
        s = current()
        devices = list(s["devices"] or [])
        if device and device not in devices:
            devices.append(device)
        fields = {"last_active": db.now(), "devices": devices}
        db.update("sessions", "id", s["id"], fields)
        return {**s, **fields}


def new_session() -> dict:
    """Start a fresh conversation. It becomes the current one for every surface (web, phone, Slipstream bar, calls)."""
    with _lock:
        now = db.now()
        return db.insert("sessions", {"id": db.new_id("ses"), "started_at": now, "last_active": now, "devices": [], "title": ""})


def open_session(session_id: str) -> dict | None:
    """Make an earlier conversation the current one everywhere: new turns from any device continue in it."""
    with _lock:
        s = db.get("sessions", "id", session_id)
        if not s:
            return None
        db.update("sessions", "id", session_id, {"last_active": db.now()})
        return {**s, "last_active": db.now()}


def listing(limit: int = 30) -> list[dict]:
    """Conversations with a title, size and last words, newest first (empty ones are hidden)."""
    rows = db.query("SELECT s.id, s.title, s.started_at, s.last_active, s.devices, "
                    "(SELECT count(*) FROM session_turns t WHERE t.session_id = s.id AND t.role IN ('user','assistant')) AS turns, "
                    "(SELECT text FROM session_turns t WHERE t.session_id = s.id AND t.role = 'assistant' ORDER BY seq DESC LIMIT 1) AS last "
                    "FROM sessions s ORDER BY s.last_active DESC LIMIT ?", [limit])
    return [{**r, "last": (r["last"] or "")[:140]} for r in rows if r["turns"]]


def add_turn(role: str, text: str, device: str = "", meta: dict | None = None, *, session_id: str | None = None) -> dict:
    text = (text or "").strip()
    with _lock:
        s = (db.get("sessions", "id", session_id) if session_id else None) or touch(device or None)
        row = {"session_id": s["id"], "role": role, "device": device, "text": text, "meta": meta or {}, "ts": db.now()}
        if text:
            db.insert("session_turns", row)
            if role == "user" and not s["title"]:
                db.update("sessions", "id", s["id"], {"title": text[:80]})
    from .events import bus
    bus.publish("session.turn", {"role": role, "device": device, "text": text[:500],
                                 "surface": (meta or {}).get("surface", ""), "seq": row.get("seq")},
                actor=role, session_id=s["id"])
    # Nothing else happens here on purpose: embedding, extraction and summaries run AFTER the call (consolidate.py).
    return row


def transcript(session_id: str | None = None, last: int = 40) -> list[dict]:
    sid = session_id or current_id()
    rows = db.query("SELECT * FROM session_turns WHERE session_id = ? ORDER BY seq DESC LIMIT ?", [sid, last])
    return list(reversed(rows))


def transcript_text(session_id: str | None = None, last: int = 30) -> str:
    return "\n".join(f"{t['role']} ({t['device'] or 'unknown device'}): {t['text']}" for t in transcript(session_id, last)
                     if t["role"] in ("user", "assistant"))


def list_sessions(limit: int = 20) -> list[dict]:
    return db.query("SELECT * FROM sessions ORDER BY last_active DESC LIMIT ?", [limit])
