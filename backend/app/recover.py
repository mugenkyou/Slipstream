"""What happens to running work when the backend restarts.

A task's coroutines die with the process. Silently dropping the work (the old behaviour: mark it FAILED) lost real
requests, so on startup each interrupted task is judged by one deterministic rule:

  RESUME   everything it already ran is read-only or harmless to repeat, the user approved nothing for it, and it has
           not been resumed before -> it is started again with the same instruction and plan (the old one is closed
           as "resumed as <new id>" so the trace shows the link).
  FAIL     it had already begun an action with side effects (sending, tapping the phone, setting reminders, driving a
           browser) or the user had approved something -> NOT repeated (a second email, a double tap, a double order
           is worse than a failure) and marked failed with the reason, so the user can say it again.

Tasks waiting for an offline device (WAITING_DEVICE) are untouched: they are meant to survive restarts."""

from __future__ import annotations

import logging

from . import db
from .events import bus

log = logging.getLogger("equal.recover")
ACTIVE = ("CREATED", "PLANNING", "RUNNING", "SYNTHESIZING")
NOT_STARTED = {"QUEUED", "SKIPPED"}
REPLY_SOURCES = {"text", "pending", "queued", "background"}


def _init() -> None:
    db.execute("CREATE TABLE IF NOT EXISTS task_resumes (task_id TEXT PRIMARY KEY, from_id TEXT, n INTEGER, at REAL)")


def judge(task: dict) -> tuple[bool, str]:
    """(resume?, reason). Pure function of what is in the database."""
    if task.get("source") == "quick":
        return False, "it was still being handled, and what it had already done is never repeated automatically"
    runs = db.query("SELECT role, status FROM agent_runs WHERE task_id = ?", [task["id"]])
    from .agents import REGISTRY
    unsafe = sorted({r["role"] for r in runs if r["status"] not in NOT_STARTED
                     and not getattr(REGISTRY.get(r["role"]), "repeatable", False)})      # unknown role: not repeated
    if unsafe:
        return False, f"it had already started {', '.join(unsafe)} actions, which are never repeated automatically"
    if db.query("SELECT 1 FROM approvals WHERE task_id = ? AND status = 'approved' LIMIT 1", [task["id"]]):
        return False, "you had already approved something for it"
    prior = db.query("SELECT n FROM task_resumes WHERE task_id = ?", [task["id"]])
    if prior and prior[0]["n"] >= 1:
        return False, "it was already resumed once and stopped again"
    if task.get("source") == "share":
        return False, "the shared content it was working on isn't kept"
    return True, ""


def interrupted(submit) -> dict:
    """Run once at startup, BEFORE leftover agent runs/approvals are closed. `submit` is supervisor.submit."""
    _init()
    from .supervisor import Plan
    out = {"resumed": [], "failed": []}
    marks = ",".join("?" * len(ACTIVE))
    for t in db.query(f"SELECT * FROM tasks WHERE status IN ({marks}) AND source != 'system' ORDER BY created_at", list(ACTIVE)):
        ok, why = judge(t)
        if ok:
            plan = None
            if isinstance(t.get("plan"), dict) and t["plan"].get("steps"):
                try:
                    plan = Plan(**t["plan"])
                except Exception:
                    plan = None                                    # re-plan from the instruction
            try:
                new = submit(t["instruction"], source=t["source"], language=t.get("language"), plan=plan,
                             session_id=t.get("session_id"), origin_device=t.get("origin_device"),
                             target_device=t.get("target_device"), record_reply=t["source"] in REPLY_SOURCES)
            except Exception as e:
                ok, why = False, f"it couldn't be restarted ({type(e).__name__})"
            else:
                db.execute("INSERT OR REPLACE INTO task_resumes (task_id, from_id, n, at) VALUES (?, ?, 1, ?)", [new["id"], t["id"], db.now()])
                db.update("tasks", "id", t["id"], {"status": "CANCELLED", "error": f"Resumed after a restart as {new['id']}"})
                bus.publish("task.resumed", {"from": t["id"], "to": new["id"], "instruction": t["instruction"][:120]}, task_id=new["id"])
                out["resumed"].append(new["id"])
                continue
        db.update("tasks", "id", t["id"], {"status": "FAILED", "error": f"Interrupted by a restart; not repeated because {why}. Say it again to retry."})
        bus.publish("task.interrupted", {"task": t["id"], "reason": why}, task_id=t["id"])
        out["failed"].append(t["id"])
    if out["resumed"] or out["failed"]:
        log.info("restart recovery: resumed %d, closed %d", len(out["resumed"]), len(out["failed"]))
    return out
