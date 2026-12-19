"""Retention prunes old audit rows and orphans, and never touches the user's own data."""

import os
import sys
import tempfile
from pathlib import Path

os.environ["DATA_DIR"] = tempfile.mkdtemp(prefix="slipstream_maint_")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import db, maintenance, memory  # noqa: E402


def test_prune_removes_old_audit_rows_and_orphans_but_keeps_user_data():
    db.conn()
    now = db.now()
    day = 86400
    old, new = now - 20 * day, now - 1 * day
    for ts in (old, old, new):
        db.insert("events", {"id": db.new_id("evt"), "task_id": None, "agent_id": None, "actor": "x", "type": "t", "data": {}, "ts": ts})
    m = memory.add_memory("keep this fact about my rent", source="user")
    db.execute("CREATE TABLE IF NOT EXISTS memory_vectors (id TEXT PRIMARY KEY, model TEXT, vec BLOB)")
    db.execute("INSERT OR REPLACE INTO memory_vectors VALUES (?, 'm', x'00')", [m["id"]])
    db.execute("INSERT OR REPLACE INTO memory_vectors VALUES ('mem_gone', 'm', x'00')")
    for status, ts in (("approved", old), ("pending", old), ("expired", new)):
        db.insert("approvals", {"id": db.new_id("apr"), "task_id": "t", "agent_id": None, "kind": "approval", "action_type": "x",
                                "risk": "low", "title": status, "target": "", "payload": {}, "options": [], "status": status,
                                "decision": None, "created_at": ts, "decided_at": None})
    for src, ts in (("system", old), ("system", new), ("text", old)):
        db.insert("tasks", {"id": db.new_id("task"), "instruction": f"{src}", "language": "en-IN", "source": src, "status": "COMPLETED",
                            "plan": None, "result": None, "error": None, "created_at": ts, "updated_at": ts, "session_id": None,
                            "origin_device": None, "target_device": None})

    before = db.query("SELECT count(*) n FROM events")[0]["n"]          # other tests share this database: compare, don't assume
    out = maintenance.prune(now)
    assert out["events"] >= 2 and db.query("SELECT count(*) n FROM events")[0]["n"] == before - out["events"]
    assert db.query("SELECT count(*) n FROM events WHERE ts < ?", [now - 14 * day])[0]["n"] == 0
    assert out["approvals"] >= 1 and not db.query("SELECT 1 FROM approvals WHERE status = 'approved' AND created_at < ?", [now - 14 * day])
    assert db.query("SELECT 1 FROM approvals WHERE status = 'pending'")      # a pending question is never pruned
    assert out["system_tasks"] >= 1 and not db.query("SELECT 1 FROM tasks WHERE source = 'system' AND created_at < ?", [now - 3 * day])
    assert db.query("SELECT 1 FROM tasks WHERE source = 'text'")             # a visible task is never pruned
    assert out["memory_vectors"] >= 1 and [r["id"] for r in db.query("SELECT id FROM memory_vectors")] == [m["id"]]
    assert db.get("memories", "id", m["id"]) is not None                       # the user's memory is never pruned
