"""One request, reconstructed from what is already stored: its row, agent runs, approvals and events. No second store.

Every entry has the same shape: {seq, ts, stage, task_id, agent_id, actor, name, ok, detail}. `stage` keeps what a model
proposed apart from what ran: proposed -> rejected (never ran) | started -> reported ok / failed."""
from __future__ import annotations

import json

from . import db

# raw event type -> (stage, the data field that names it)
_STAGES = {
    "task.created": ("task.created", "instruction"), "intent.understood": ("task.interpreted", "tier"),
    "context.retrieved": ("task.context_retrieved", ""), "plan.created": ("task.plan_proposed", "intent_english"),
    "plan.fallback": ("task.plan_fallback", "reason"), "agent.created": ("agent.selected", "role"),
    "agent.progress": ("agent.progress", "operation"), "agent.error": ("agent.error", "error"),
    "mcp.call": ("tool.started", "tool"), "approval.requested": ("approval.requested", "title"),
    "approval.decided": ("approval.resolved", "id"), "approval.expired": ("approval.expired", "id"),
    "risk.decision": ("risk.decided", "tool"), "task.resumed": ("task.recovered", "from"),
    "task.interrupted": ("task.interrupted", "reason"),
}
# (words found in an error, code, what the user can do)
_REASONS = (
    (("placeholder", "invalid arguments", "not valid json", "no such tool"), "invalid_request", "Say the missing detail and try again."),
    (("repeated 3 times", "not repeating"), "repeat_refused", "Nothing was run twice. Say what should change."),
    (("approval timed out", "no answer in time"), "approval_timeout", "Ask again and answer the card."),
    (("refused", "declined", "rejected"), "refused", "Do this step yourself, or approve it when asked."),
    (("timed out", "timeout"), "timeout", "Check whether it happened before trying again."),
    (("api key", "401", "unauthorized", "no llm provider", "no language model"), "not_configured", "Add or fix the key in Settings > AI and models."),
    (("connect", "network", "unreachable", "503", "429"), "unavailable", "Check the connection and try again shortly."),
    (("offline", "not connected"), "device_offline", "Open Slipstream on that device, or choose another one."),
)


def explain(error: str) -> dict:
    """A stable code and a next action for a failure message."""
    low = (error or "").lower()
    code, action = next(((c, a) for words, c, a in _REASONS if any(w in low for w in words)),
                        ("failed", "Try again, or open Activity for details."))
    return {"code": code, "action": action, "message": (error or "")[:300]}


def _rows(task_id: str) -> list[dict]:
    return db.query("SELECT * FROM events WHERE task_id = ? ORDER BY seq", [task_id])


def outcome(task_id: str, halted: str = "") -> str:
    """completed | partial | failed | unconfirmed, from what the tools reported rather than from the reply's wording."""
    ok = failed = waiting = unsure = 0
    started: dict = {}                     # call_id -> (tool, args) still to report
    last: dict = {}                        # (tool, args) -> did its newest attempt work: a successful retry is a success
    for e in _rows(task_id):
        d = e["data"] if isinstance(e["data"], dict) else {}
        if d.get("tool") == "model_wait":                 # waiting for the model is not an action
            continue
        if e["type"] == "mcp.result" and d.get("unconfirmed"):
            started.pop(d.get("call_id"), None)
            unsure += 1
        elif e["type"] == "tool.call" and d.get("status") == "unconfirmed":
            unsure += 1
        elif e["type"] == "mcp.call":
            started[d.get("call_id")] = (d.get("tool"), json.dumps(d.get("args"), sort_keys=True))
        elif e["type"] == "mcp.result":
            last[started.pop(d.get("call_id"), e["seq"])] = bool(d.get("ok"))
        elif e["type"] == "tool.call":
            ok, failed = ok + (d.get("status") == "ok"), failed + (d.get("status") != "ok")
        elif e["type"] == "agent.step":
            failed += sum(1 for c in d.get("calls") or [] if not c.get("ok") and c.get("failure") in ("schema_violation", "loop"))
    ok, failed = ok + sum(last.values()), failed + sum(not v for v in last.values())
    waiting = len(started)                 # a call that started and has not reported: not known to have happened
    if failed and not ok:
        return "failed"
    if failed or halted:
        return "partial"
    return "unconfirmed" if waiting or unsure else "completed"


def build(task_id: str) -> dict | None:
    task = db.get("tasks", "id", task_id)
    if not task:
        return None
    entries, failures = [], []

    def add(e: dict, stage: str, name, ok=None, detail=None) -> None:
        entries.append({"seq": e["seq"], "ts": e["ts"], "stage": stage, "task_id": task_id, "agent_id": e["agent_id"],
                        "actor": e["actor"], "name": str(name or "")[:200], "ok": ok, "detail": detail or {}})

    def fail(name: str, error: str, seq: int) -> None:
        failures.append({"name": name, "seq": seq, **explain(error)})

    for e in _rows(task_id):
        t, d = e["type"], e["data"] if isinstance(e["data"], dict) else {}
        if t == "mcp.result" and not d.get("unconfirmed"):
            add(e, "tool.completed" if d.get("ok") else "tool.failed", d.get("tool"), bool(d.get("ok")),
                {"call_id": d.get("call_id"), "ms": d.get("ms"), "reported": str(d.get("result") or "")[:600]})
            if not d.get("ok"):
                fail(str(d.get("tool")), str(d.get("result") or ""), e["seq"])
        elif t == "tool.call":
            good = d.get("status") == "ok"
            add(e, "tool.completed" if good else "tool.failed", d.get("tool"), good,
                {"input": d.get("input"), "reported": d.get("output"), "ms": d.get("duration_ms")})
            if not good:
                fail(str(d.get("tool")), str(d.get("output") or d.get("status")), e["seq"])
        elif t == "agent.step":
            for c in d.get("calls") or []:       # a proposed call that never ran has no tool.started entry
                if not c.get("ok") and c.get("failure") in ("schema_violation", "loop"):
                    add(e, "tool.rejected", c.get("tool"), False, {"why": c.get("failure")})
                    fail(str(c.get("tool")), "invalid arguments" if c["failure"] == "schema_violation" else "not repeating", e["seq"])
        elif t == "agent.status":
            status = str(d.get("status", "")).upper()
            add(e, f"agent.{status.lower()}", e["actor"], {"COMPLETED": True, "FAILED": False}.get(status), d)
            if status == "FAILED":
                fail(e["actor"], str(d.get("error") or ""), e["seq"])
        elif t == "task.status":
            status = str(d.get("status", "")).lower()
            add(e, f"task.{status}", "", {"completed": True, "failed": False}.get(status), d)
        elif t == "task.completed":
            add(e, "task.finished", d.get("outcome"), d.get("outcome") == "completed", {"said": str(d.get("spoken") or "")[:600]})
        elif t in _STAGES:
            stage, key = _STAGES[t]
            add(e, stage, d.get(key) if key else "", d.get("approved") if t == "approval.decided" else None, d)

    worked: dict[str, int] = {}
    for x in entries:
        if x["stage"] == "tool.completed":
            worked[x["name"]] = x["seq"]
    failures = [f for f in failures if worked.get(f["name"], 0) < f.pop("seq", 0)]     # a later success answers it
    result = task.get("result") or {}
    if task["status"] == "FAILED" and task.get("error"):
        failures.append({"name": "task", **explain(task["error"])})
    return {"task_id": task_id, "instruction": task["instruction"], "source": task["source"], "status": task["status"],
            "outcome": result.get("outcome") or {"FAILED": "failed", "CANCELLED": "cancelled"}.get(task["status"]),
            "entries": entries, "failures": failures,
            "pending_approvals": db.query("SELECT id, title, target, risk, created_at FROM approvals WHERE task_id = ? "
                                          "AND status = 'pending'", [task_id]),
            "agents": db.query("SELECT id, role, title, status, depends_on, attempts, error, started_at, finished_at "
                               "FROM agent_runs WHERE task_id = ? ORDER BY created_at", [task_id])}
