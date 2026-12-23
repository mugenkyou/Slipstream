"""Reminders and scheduled tasks: things that happen LATER, on a clock.

Two kinds, one table:
  reminder  at the time, Slipstream tells you (bar, web app, speech if you are there)
  task      at the time, Slipstream DOES it ("every morning at 8 summarize my mail", "at 6 pm open Bloomberg"), by running the
            instruction through the same agent as a request you typed. Anything that sends or pays still waits for your Yes.

The user can add them by hand (Activity page) or just say it (the agent's add_reminder / schedule_task tools).
A runner ticks every few seconds. A firing is claimed BEFORE it runs, so a crash or restart never repeats it."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone

from . import db
from .events import bus

log = logging.getLogger("equal.schedules")
IST = timezone(timedelta(hours=5, minutes=30))
REPEATS = {"", "daily", "weekdays", "weekly"}
TICK_S = 10
LATE_S = 300            # fired this long after its time (the app was off): say it was missed

SCHEMA = """
CREATE TABLE IF NOT EXISTS schedules (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    instruction TEXT NOT NULL DEFAULT '',      -- empty = just remind; otherwise what Slipstream should do
    kind TEXT NOT NULL DEFAULT 'reminder',     -- reminder | task
    due_at REAL NOT NULL,                      -- next time it fires
    repeat TEXT NOT NULL DEFAULT '',           -- '' | daily | weekdays | weekly
    status TEXT NOT NULL DEFAULT 'active',     -- active | done | cancelled
    source TEXT NOT NULL DEFAULT 'user',
    created_at REAL NOT NULL,
    last_run_at REAL,
    last_result TEXT
);
CREATE INDEX IF NOT EXISTS idx_schedules_due ON schedules(status, due_at);
"""
_ready = False


def init() -> None:
    global _ready
    with db._lock:
        c = db.conn()
        c.executescript(SCHEMA)
        c.commit()
    _ready = True


def _ensure() -> None:
    if not _ready:
        init()


def parse_when(when_iso: str = "", in_minutes: float = 0, now: float | None = None) -> float | None:
    """'2026-11-23T08:00+05:30' or a number of minutes from now -> epoch seconds (None if neither makes sense)."""
    now = now or db.now()
    if in_minutes and in_minutes > 0:
        return now + min(float(in_minutes), 60 * 24 * 366) * 60
    if when_iso:
        try:
            dt = datetime.fromisoformat(when_iso.strip().replace("Z", "+00:00"))
        except ValueError:
            return None
        return (dt if dt.tzinfo else dt.replace(tzinfo=IST)).timestamp()
    return None


def next_after(due_at: float, repeat: str) -> float | None:
    """The next firing after `due_at` for a repeating schedule (same time of day, IST); None if it does not repeat."""
    if repeat not in ("daily", "weekdays", "weekly"):
        return None
    dt = datetime.fromtimestamp(due_at, IST)
    step = timedelta(days=7 if repeat == "weekly" else 1)
    nxt = dt + step
    while repeat == "weekdays" and nxt.weekday() >= 5:
        nxt += timedelta(days=1)
    while nxt.timestamp() <= db.now():                 # skip anything already in the past (the app was off for days)
        nxt += step
        while repeat == "weekdays" and nxt.weekday() >= 5:
            nxt += timedelta(days=1)
    return nxt.timestamp()


def add(title: str, due_at: float, *, instruction: str = "", repeat: str = "", source: str = "user") -> dict:
    _ensure()
    title = (title or "").strip()[:200]
    instruction = (instruction or "").strip()[:2000]
    if not title and instruction:
        title = instruction[:80]
    if not title:
        raise ValueError("A reminder needs a title.")
    if repeat not in REPEATS:
        raise ValueError("repeat must be daily, weekdays, weekly or empty")
    if due_at < db.now() - 60:
        raise ValueError("That time has already passed.")
    row = db.insert("schedules", {"id": db.new_id("sch"), "title": title, "instruction": instruction,
                                  "kind": "task" if instruction else "reminder", "due_at": due_at, "repeat": repeat,
                                  "status": "active", "source": source, "created_at": db.now()})
    bus.publish("schedule.added", {"id": row["id"], "title": title, "kind": row["kind"], "due_at": due_at, "repeat": repeat},
                actor="schedules")
    return row


def listing(include_finished: bool = False, limit: int = 60) -> list[dict]:
    _ensure()
    if include_finished:
        return db.query("SELECT * FROM schedules WHERE status != 'cancelled' ORDER BY status = 'active' DESC, due_at LIMIT ?", [limit])
    return db.query("SELECT * FROM schedules WHERE status = 'active' ORDER BY due_at LIMIT ?", [limit])


def find(ref: str) -> dict | None:
    """By id, or by (part of) the title of an active schedule."""
    _ensure()
    row = db.get("schedules", "id", ref)
    if row:
        return row
    needle = (ref or "").strip().lower()
    hits = [r for r in listing() if needle and needle in r["title"].lower()]
    return hits[0] if len(hits) == 1 else None


def cancel(ref: str) -> dict | None:
    row = find(ref)
    if not row or row["status"] != "active":
        return None
    db.update("schedules", "id", row["id"], {"status": "cancelled"})
    bus.publish("schedule.cancelled", {"id": row["id"], "title": row["title"]}, actor="schedules")
    return {**row, "status": "cancelled"}


def reschedule(ref: str, due_at: float, repeat: str | None = None) -> dict | None:
    """Move an active reminder or task to a new time (same id, title and instruction)."""
    row = find(ref)
    if not row or row["status"] != "active":
        return None
    if due_at < db.now() - 60:
        raise ValueError("That time has already passed.")
    if repeat is not None and repeat not in REPEATS:
        raise ValueError("repeat must be daily, weekdays, weekly or empty")
    changes = {"due_at": due_at, **({"repeat": repeat} if repeat is not None else {})}
    db.update("schedules", "id", row["id"], changes)
    bus.publish("schedule.moved", {"id": row["id"], "title": row["title"], "due_at": due_at}, actor="schedules")
    return {**row, **changes}


def due(now: float | None = None) -> list[dict]:
    _ensure()
    return db.query("SELECT * FROM schedules WHERE status = 'active' AND due_at <= ? ORDER BY due_at", [now or db.now()])


async def fire(row: dict, run_task, *, now: float | None = None, advance: bool = True) -> dict:
    """Claim, then run. `run_task(instruction) -> str` does the work through the agent and returns what it says."""
    now = now or db.now()
    late = now - row["due_at"] > LATE_S
    # advance=False is the "Run now" button: a repeating schedule keeps its own next time, a one-off is finished.
    nxt = next_after(row["due_at"], row["repeat"]) if advance else (row["due_at"] if row["repeat"] else None)
    db.update("schedules", "id", row["id"], {"status": "active" if nxt else "done", "due_at": nxt or row["due_at"],
                                             "last_run_at": now})                  # claimed: never fires twice
    when = datetime.fromtimestamp(row["due_at"], IST).strftime("%I:%M %p").lstrip("0")
    prefix = f"(missed at {when}) " if late else ""
    if row["kind"] == "task":
        try:
            result = (await run_task(row["instruction"]) or "").strip()
            ok = True
        except Exception as e:                                                      # a failing job must not stop the runner
            log.warning("scheduled task %s failed: %s", row["id"], type(e).__name__)
            result, ok = f"I couldn't finish that: {e}", False
        text = f"{prefix}Scheduled: {row['title']}. {result}".strip()
    else:
        result, ok = "", True
        text = f"{prefix}Reminder: {row['title']}"
    db.update("schedules", "id", row["id"], {"last_result": (result or text)[:1500]})
    bus.publish("schedule.fired", {"id": row["id"], "title": row["title"], "kind": row["kind"], "text": text,
                                   "repeat": row["repeat"], "result": result[:1500], "ok": ok, "late": late}, actor="schedules")
    return {"id": row["id"], "text": text}


def history(limit: int = 40) -> list[dict]:
    """Every time a reminder or scheduled task went off, newest first. Runs recorded before `ok` existed have it as None."""
    rows = db.query("SELECT seq, ts, data FROM events WHERE type = 'schedule.fired' ORDER BY seq DESC LIMIT ?", [limit])
    return [{"seq": r["seq"], "ts": r["ts"], "title": r["data"].get("title", ""), "kind": r["data"].get("kind", ""),
             "result": r["data"].get("result", ""), "ok": r["data"].get("ok"), "late": bool(r["data"].get("late"))} for r in rows]


async def _run_one(row: dict, run_task) -> None:
    from . import sessions
    try:
        out = await fire(row, run_task)
        sessions.add_turn("assistant", out["text"], "", {"schedule_id": row["id"]})   # visible in the conversation feed
    except Exception as e:
        log.warning("schedule %s failed: %s", row.get("id"), e)


async def loop(run_task) -> None:
    """Runs for the life of the app: fires what is due. Each firing is claimed before it runs, so none fires twice."""
    _ensure()
    tasks: set = set()                                      # keep references so running firings are not garbage collected
    while True:
        try:
            for row in due():                                   # each firing is claimed first, so they can run side by side:
                tasks.add(asyncio.create_task(_run_one(row, run_task)))      # a slow task never delays the reminders behind it
            tasks.intersection_update({t for t in tasks if not t.done()})
            await asyncio.sleep(TICK_S)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            log.warning("schedule tick failed: %s", e)
            await asyncio.sleep(TICK_S)


def describe(row: dict) -> dict:
    """The row as the UI shows it."""
    return {**row, "when": datetime.fromtimestamp(row["due_at"], IST).isoformat(timespec="minutes")}
