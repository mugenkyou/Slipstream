"""Restart recovery: resume what is safe to repeat, never repeat what had side effects, never loop."""

import os
import sys
import tempfile
from pathlib import Path

os.environ["DATA_DIR"] = tempfile.mkdtemp(prefix="slipstream_recover_")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import db, recover  # noqa: E402


def make_task(status="RUNNING", source="text", roles=(), approved=False, plan=True):
    ts = db.now()
    tid = db.new_id("task")
    db.insert("tasks", {"id": tid, "instruction": f"do {tid}", "language": "en-IN", "source": source, "status": status,
                        "plan": {"language": "en-IN", "intent_english": "x", "steps": [
                            {"id": "s1", "agent": "memory", "title": "m", "instruction": "m", "depends_on": []}]} if plan else None,
                        "result": None, "error": None, "created_at": ts, "updated_at": ts, "session_id": None,
                        "origin_device": "desktop", "target_device": None})
    for i, (role, st) in enumerate(roles):
        db.insert("agent_runs", {"id": db.new_id("agt"), "task_id": tid, "step_id": f"s{i}", "role": role, "title": role,
                                 "instruction": "x", "depends_on": [], "status": st, "current_operation": "", "output": None,
                                 "error": None, "attempts": 1, "created_at": ts})
    if approved:
        db.insert("approvals", {"id": db.new_id("apr"), "task_id": tid, "agent_id": None, "kind": "approval", "action_type": "x",
                                "risk": "low", "title": "t", "target": "", "payload": {}, "options": [], "status": "approved",
                                "decision": {"approved": True}, "created_at": ts, "decided_at": ts})
    return tid


class Recorder:
    def __init__(self):
        self.calls = []

    def __call__(self, instruction, **kw):
        self.calls.append((instruction, kw))
        return {"id": f"new_{len(self.calls)}"}


def test_safe_work_resumes_and_is_linked():
    db.conn()
    safe = make_task(roles=[("memory", "COMPLETED"), ("research", "RUNNING"), ("comms", "QUEUED")])
    rec = Recorder()
    out = recover.interrupted(rec)
    assert out["resumed"] == ["new_1"] and out["failed"] == []
    assert rec.calls[0][0] == f"do {safe}" and rec.calls[0][1]["plan"] is not None and rec.calls[0][1]["record_reply"] is True
    old = db.get("tasks", "id", safe)
    assert old["status"] == "CANCELLED" and "new_1" in old["error"]
    assert db.query("SELECT from_id FROM task_resumes WHERE task_id = 'new_1'")[0]["from_id"] == safe


def test_work_with_side_effects_is_never_repeated():
    for roles in ([("comms", "RUNNING")], [("phone", "COMPLETED")], [("reminder", "RUNNING")], [("browser", "RUNNING")]):
        t = make_task(roles=roles)
        rec = Recorder()
        out = recover.interrupted(rec)
        assert out["resumed"] == [] and out["failed"] == [t] and rec.calls == [], roles
        assert "not repeated" in db.get("tasks", "id", t)["error"] and db.get("tasks", "id", t)["status"] == "FAILED"


def test_approved_actions_and_second_interruptions_are_not_resumed():
    t = make_task(roles=[("memory", "COMPLETED")], approved=True)
    assert recover.interrupted(Recorder())["failed"] == [t]
    t2 = make_task(roles=[("memory", "RUNNING")])
    db.execute("INSERT OR REPLACE INTO task_resumes (task_id, from_id, n, at) VALUES (?, 'older', 1, 0)", [t2])
    out = recover.interrupted(Recorder())
    assert out["failed"] == [t2] and "already resumed once" in db.get("tasks", "id", t2)["error"]


def test_waiting_device_system_and_finished_tasks_are_left_alone():
    w = make_task(status="WAITING_DEVICE")
    s = make_task(source="system")
    d = make_task(status="COMPLETED")
    rec = Recorder()
    out = recover.interrupted(rec)
    assert out == {"resumed": [], "failed": []} and rec.calls == []
    assert db.get("tasks", "id", w)["status"] == "WAITING_DEVICE" and db.get("tasks", "id", s)["status"] == "RUNNING"
    assert db.get("tasks", "id", d)["status"] == "COMPLETED"


def test_task_with_no_plan_yet_is_replanned_not_lost():
    t = make_task(status="PLANNING", plan=False)
    rec = Recorder()
    assert recover.interrupted(rec)["resumed"] == ["new_1"] and rec.calls[0][1]["plan"] is None
    assert db.get("tasks", "id", t)["status"] == "CANCELLED"
