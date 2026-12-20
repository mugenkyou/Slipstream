import pytest

from app import db, insights, profile, ui_prefs


def test_appearance_and_picture_are_saved_checked_and_kept_out_of_the_profile():
    saved = ui_prefs.save({"theme": "dark", "avatar_seed": "abc", "avatar_image": "data:image/png;base64,AAAA", "junk": 1})
    assert saved["theme"] == "dark" and ui_prefs.get()["avatar_seed"] == "abc" and "junk" not in ui_prefs.get()
    assert "avatar" not in str(profile.get()) + str(db.get_profile())
    for bad in ({"theme": "neon"}, {"avatar_image": "data:image/svg+xml;base64,AAAA"}, {"avatar_image": "https://x/y.png"}):
        with pytest.raises(ValueError):
            ui_prefs.save(bad)
    assert ui_prefs.get()["theme"] == "dark"


def test_insights_count_only_what_was_recorded():
    before = insights.build(7)
    now = db.now()
    for i, status in enumerate(("COMPLETED", "COMPLETED", "FAILED", "RUNNING")):
        db.insert("tasks", {"id": f"ins{i}", "instruction": "x", "status": status, "source": "text",
                            "created_at": now - 4, "updated_at": now - 2})
    for i, ok in enumerate((True, False) * 20):
        db.insert("events", {"id": f"insev{i}", "actor": "mcp", "type": "mcp.result",
                             "data": {"tool": "ins_tool", "ok": ok, "ms": 100}, "ts": now})
    after = insights.build(7)
    delta = {k: after["totals"][k] - before["totals"][k] for k in after["totals"]}
    assert delta == {"total": 4, "completed": 2, "failed": 1, "other": 1}
    assert len(after["daily"]) == 7 and sum(d["completed"] for d in after["daily"]) == after["totals"]["completed"]
    assert {"name": "ins_tool", "runs": 40, "failed": 20, "avg_ms": 100} in after["tools"]
    assert insights.build(9999)["days"] == 90


def test_a_quick_command_is_timed_by_its_request_not_its_row(monkeypatch):
    rows = {"tasks": [{"id": "q", "status": "COMPLETED", "source": "quick", "created_at": db.now(), "updated_at": db.now()}],
            "turn.timing": [{"task_id": "q", "data": {"ms": 75}}]}
    monkeypatch.setattr(db, "query", lambda sql, args=(): rows["tasks"] if "FROM tasks" in sql else rows["turn.timing"] if "'turn.timing'" in sql else [])
    assert insights.build(7)["avg_ms"] == 75
