import asyncio
import json
from datetime import datetime

import pytest

from app import db, schedules, tools_ext


def _run(coro):
    return asyncio.run(coro)


def test_parse_when_minutes_and_iso():
    now = 1_800_000_000.0
    assert schedules.parse_when(in_minutes=10, now=now) == now + 600
    iso = schedules.parse_when("2026-11-23T08:00:00+05:30")
    assert datetime.fromtimestamp(iso, schedules.IST).hour == 8
    assert schedules.parse_when("not a time") is None and schedules.parse_when() is None


def test_add_list_cancel_and_validation():
    row = schedules.add("Call Raj", db.now() + 600)
    assert row["kind"] == "reminder" and row["status"] == "active"
    assert any(r["id"] == row["id"] for r in schedules.listing())
    with pytest.raises(ValueError):
        schedules.add("old", db.now() - 3600)
    with pytest.raises(ValueError):
        schedules.add("x", db.now() + 60, repeat="hourly")
    assert schedules.cancel("call raj")["status"] == "cancelled"          # by part of the title
    assert not any(r["id"] == row["id"] for r in schedules.listing())


def test_next_after_repeats_in_ist_and_skips_weekends():
    friday = datetime(2026, 11, 27, 9, 0, tzinfo=schedules.IST).timestamp()
    nxt = schedules.next_after(friday, "weekdays")
    assert nxt is None or datetime.fromtimestamp(nxt, schedules.IST).weekday() < 5
    assert schedules.next_after(friday, "") is None


def test_reminder_fires_once_and_task_runs_the_instruction():
    seen = []

    async def runner(instruction):
        seen.append(instruction)
        return "Done: 3 new mails."

    rem = schedules.add("Stretch", db.now() + 1)
    task = schedules.add("Morning mail", db.now() + 1, instruction="summarize my last 3 mails")
    later = db.now() + 5
    due = schedules.due(later)
    assert {r["id"] for r in due} >= {rem["id"], task["id"]}
    out = [_run(schedules.fire(r, runner, now=later)) for r in due if r["id"] in (rem["id"], task["id"])]
    assert seen == ["summarize my last 3 mails"]
    assert any("Reminder: Stretch" in o["text"] for o in out) and any("Done: 3 new mails." in o["text"] for o in out)
    assert not any(r["id"] in (rem["id"], task["id"]) for r in schedules.due(later + 60))     # claimed: never twice
    assert db.get("schedules", "id", rem["id"])["status"] == "done"


def test_repeating_task_stays_active_with_a_later_time():
    async def runner(_):
        return "ok"
    row = schedules.add("Daily news", db.now() + 1, instruction="read me the news", repeat="daily")
    _run(schedules.fire(row, runner, now=db.now() + 5))
    after = db.get("schedules", "id", row["id"])
    assert after["status"] == "active" and after["due_at"] > db.now() + 3600


def test_a_failing_task_does_not_break_the_runner():
    async def boom(_):
        raise RuntimeError("network down")
    row = schedules.add("Fails", db.now() + 1, instruction="do the thing")
    out = _run(schedules.fire(row, boom, now=db.now() + 5))
    assert "couldn't finish" in out["text"]


def test_agent_tools_schedule_in_minutes_and_report_errors():
    ok = json.loads(tools_ext.add_reminder("Drink water", in_minutes=30))
    assert ok["status"] == "scheduled" and ok["id"]
    assert "error" in json.loads(tools_ext.add_reminder("No time"))
    t = json.loads(tools_ext.schedule_task("open bloomberg", in_minutes=60, repeat="weekdays"))
    assert t["status"] == "scheduled"
    listed = json.loads(tools_ext.list_schedules())["schedules"]
    assert {ok["id"], t["id"]} <= {r["id"] for r in listed}
    assert json.loads(tools_ext.cancel_schedule(ok["id"]))["status"] == "cancelled"


def test_new_chat_and_open_chat_follow_everywhere():
    from app import sessions
    a = sessions.current_id()
    sessions.add_turn("user", "first chat message", "desktop", session_id=a)
    b = sessions.new_session()["id"]
    assert sessions.current_id() == b                        # every surface now continues in the new chat
    sessions.add_turn("user", "second chat message", "phone", session_id=b)
    assert sessions.open_session(a)["id"] == a
    assert sessions.current_id() == a                        # reopening the first one makes it current again
    ids = [c["id"] for c in sessions.listing()]
    assert a in ids and b in ids and sessions.open_session("nope") is None


def test_act_on_toggle_decides_the_device_for_every_surface(monkeypatch):
    from app import devices, router
    assert devices.target() == ""
    assert devices.set_target("phone") == "phone" and devices.target() == "phone"
    seen = {}

    async def fake_handle(text, *, device, **kw):
        seen["device"], seen["pc_only"] = device, devices.pc_only()
        return {"reply": "ok"}
    monkeypatch.setattr(router, "_handle", fake_handle)
    asyncio.run(router.handle("open youtube", device="desktop"))          # asked on the PC, PC not chosen
    assert seen == {"device": "phone", "pc_only": False}
    devices.set_target("desktop")
    asyncio.run(router.handle("open youtube", device="phone"))            # asked on the phone, PC chosen
    assert seen == {"device": "desktop", "pc_only": True}
    assert devices.set_target("nonsense") == "" and devices.target() == ""


def test_whatsapp_handoff_reaches_the_feed_and_only_safe_links():
    from app import main, sessions
    from app.events import bus
    sid = sessions.current_id()
    bus.publish("comms.handoff", {"channel": "whatsapp", "message": "hi", "handoffs": [
        {"recipient": "Mummy", "link": "https://wa.me/919876543210?text=hi"},
        {"recipient": "Evil", "link": "javascript:alert(1)"}]}, actor="comms", session_id=sid)
    feed = main.session_activity(after=db.now() - 60)
    links = [h["link"] for h in feed["handoffs"]]
    assert "https://wa.me/919876543210?text=hi" in links and not any(l.startswith("javascript:") for l in links)
    assert next(h for h in feed["handoffs"] if "wa.me" in h["link"])["label"] == "WhatsApp"


def test_run_now_on_a_repeating_schedule_keeps_its_time():
    async def runner(_):
        return "ok"
    due = db.now() + 3 * 3600
    row = schedules.add("Daily news", due, instruction="read me the news", repeat="daily")
    _run(schedules.fire(row, runner, advance=False))                       # the Run now button
    after = db.get("schedules", "id", row["id"])
    assert after["status"] == "active" and after["due_at"] == due           # still fires at its own time
    one = schedules.add("Once", db.now() + 3600)
    _run(schedules.fire(one, runner, advance=False))
    assert db.get("schedules", "id", one["id"])["status"] == "done"          # a one-off is finished by running it


def test_update_memory_tool_saves_new_turns_and_reports_honestly():
    import asyncio as _a
    from app import consolidate, db, sessions, tools_ext
    sid = sessions.current_id()
    sessions.add_turn("user", "My dentist appointment is next Tuesday at 4 pm", "phone", session_id=sid)

    async def fake(session_id, **kw):
        db.insert("memories", {"id": db.new_id("mem"), "category": "semantic", "content": "Dentist next Tuesday 4 pm", "source": "conversation:phone",
                               "confidence": 0.8, "status": "active", "sensitive": 0, "meta": {}, "created_at": db.now(), "updated_at": db.now()})
        return {"facts": 1, "commitments": 0, "summary": "Dentist"}
    import pytest
    mp = pytest.MonkeyPatch(); mp.setattr(consolidate, "consolidate", fake)
    try:
        out = json.loads(_a.run(tools_ext.update_memory()))
    finally:
        mp.undo()
    assert out["updated"] is True and out["new_memories"] == 1 and out["facts"] == 1


def test_reschedule_moves_time_and_keeps_the_item():
    row = schedules.add("Standup", db.now() + 3600)
    out = json.loads(tools_ext.reschedule("standup", in_minutes=75))
    assert out["status"] == "moved" and out["id"] == row["id"]
    moved = schedules.find(row["id"])
    assert abs(moved["due_at"] - (db.now() + 75 * 60)) < 5 and moved["title"] == "Standup" and moved["status"] == "active"
    assert "error" in json.loads(tools_ext.reschedule("nothing like this", in_minutes=5))
    schedules.cancel(row["id"])
    assert "error" in json.loads(tools_ext.reschedule("standup", in_minutes=5))      # a cancelled one stays cancelled


def test_change_calendar_item_moves_and_removes():
    a = db.insert("memories", {"id": db.new_id("mem"), "content": "Deep build test", "category": "calendar", "status": "active",
                               "due_at": db.now() + 7200, "created_at": db.now(), "updated_at": db.now(), "source": "test"})
    out = json.loads(tools_ext.change_calendar_item("deep build test", in_minutes=135))
    assert out["status"] == "moved"
    assert abs(db.query("SELECT due_at FROM memories WHERE id = ?", [a["id"]])[0]["due_at"] - (db.now() + 135 * 60)) < 5
    assert json.loads(tools_ext.change_calendar_item("deep build test", remove=True))["status"] == "removed"
    assert "error" in json.loads(tools_ext.change_calendar_item("deep build test", in_minutes=5))


def test_history_keeps_every_run_and_says_which_failed():
    async def broken(_):
        raise RuntimeError("no network")

    async def fine(_):
        return "Read."
    row = schedules.add("Nightly news", db.now() + 1, instruction="read the news", repeat="daily")
    _run(schedules.fire(row, broken, now=db.now() + 2))
    _run(schedules.fire(db.get("schedules", "id", row["id"]), fine, now=db.now() + 3))
    runs = [r for r in schedules.history() if r["title"] == "Nightly news"]
    assert [r["ok"] for r in runs] == [True, False] and "no network" in runs[1]["result"]
    schedules.cancel(row["id"])
