"""The progress dropdown's data: tool steps with brand + label, team agents, and every pending approval."""

import os
import sys
import tempfile
from pathlib import Path

os.environ["DATA_DIR"] = tempfile.mkdtemp(prefix="slipstream_activity_")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402

from app import brands, db  # noqa: E402


def test_step_info_picks_label_and_brand_from_tool_or_arguments():
    assert brands.step_info("my_calendar", {})["brand"] == "googlecalendar"
    assert brands.step_info("groww_portfolio", {}) == {"label": "Checking your Groww portfolio", "brand": "groww"}
    assert brands.step_info("open_on_phone", {"app": "YouTube"}) == {"label": "Opening YouTube on your phone", "brand": "youtube"}
    assert brands.step_info("open_on_phone", {"app": "Zomato"})["brand"] == "zomato"
    assert brands.step_info("message_someone", {"who": "Priya", "channel": "whatsapp"}) == {"label": "Drafting a message to Priya", "brand": "whatsapp"}
    assert brands.step_info("read_page", {"url": "https://www.youtube.com/watch?v=1"}) == {"label": "Reading youtube.com", "brand": "youtube"}
    assert brands.step_info("some_new_tool", {})["brand"] == "slipstream"                    # unknown -> neutral, never a crash
    assert brands.agent_info("comms", "Message Raj", "send a whatsapp message")["brand"] == "whatsapp"


def test_calls_and_results_pair_up_in_order():
    ev = [{"seq": 1, "type": "mcp.call", "ts": 1.0, "data": {"tool": "my_calendar", "args": {}}},
          {"seq": 2, "type": "mcp.call", "ts": 1.1, "data": {"tool": "world_news", "args": {}}},
          {"seq": 3, "type": "mcp.result", "ts": 1.5, "data": {"tool": "world_news", "ok": True, "ms": 400}},
          {"seq": 4, "type": "mcp.call", "ts": 2.0, "data": {"tool": "my_calendar", "args": {}}}]
    s = brands.activity(ev)
    assert [(x["tool"], x["status"]) for x in s] == [("my_calendar", "running"), ("world_news", "ok"), ("my_calendar", "running")]


def test_activity_endpoint_includes_steps_agents_and_pending_approvals():
    from app import approvals, sessions
    from app.events import bus
    from app.main import app
    with TestClient(app) as c:        # start the app first: its startup cleanup cancels leftovers from older runs
        db.conn()
        sid = sessions.current_id()
        t0 = db.now()
        bus.publish("mcp.call", {"tool": "groww_portfolio", "args": {}}, actor="mcp", session_id=sid)
        bus.publish("mcp.result", {"tool": "groww_portfolio", "ok": True, "ms": 812}, actor="mcp", session_id=sid)
        bus.publish("mcp.call", {"tool": "open_on_phone", "args": {"app": "zomato"}}, actor="mcp", session_id=sid)
        task_id = db.new_id("task")
        db.insert("tasks", {"id": task_id, "instruction": "x", "language": "en-IN", "source": "text", "status": "RUNNING", "plan": None,
                            "result": None, "error": None, "created_at": db.now(), "updated_at": db.now(), "session_id": sid,
                            "origin_device": None, "target_device": None})
        db.insert("agent_runs", {"id": db.new_id("agt"), "task_id": task_id, "step_id": "s1", "role": "research", "title": "Find news",
                                 "instruction": "find", "depends_on": [], "status": "RUNNING", "current_operation": "Searching",
                                 "output": None, "error": None, "attempts": 1, "created_at": db.now()})
        row = {"id": db.new_id("apr"), "task_id": task_id, "agent_id": None, "kind": "approval", "action_type": "trade.groww.place_order",
               "risk": "high", "title": "Buy 1 × TCS on Groww?", "target": "Your Groww account", "payload": {"message": "BUY 1 × TCS"},
               "options": [], "status": "pending", "decision": None, "created_at": db.now(), "decided_at": None}
        db.insert("approvals", row)
        h = {"X-Equal-Token": os.getenv("APP_TOKEN", "")} if os.getenv("APP_TOKEN") else {}
        d = c.get(f"/api/v1/session/activity?after={t0 - 1}", headers=h).json()
    steps = {s["tool"]: s for s in d["steps"]}
    assert steps["groww_portfolio"]["status"] == "ok" and steps["groww_portfolio"]["brand"] == "groww" and steps["groww_portfolio"]["ms"] == 812
    assert steps["open_on_phone"]["status"] == "running" and steps["open_on_phone"]["brand"] == "zomato"
    assert d["agents"][0]["role_label"] == "Research" and d["agents"][0]["status"] == "RUNNING"
    assert d["approvals"][0]["title"] == "Buy 1 × TCS on Groww?"            # an approval raised mid-run always reaches the UI
    assert d["active"] is True


def test_feed_items_carry_their_own_logo_and_color():
    s = brands.style("groww")
    assert s["color"] == "#00D09C" and s["logo"] == "/app2/logos/groww.ico"
    assert brands.style("youtube") == {"color": "#FF0000", "logo": "/api/v1/logo?brand=youtube"}
    assert brands.style("slipstream") == {"color": "#0a0a0a", "logo": None}                  # neutral icon: no file
    steps = brands.activity([{"seq": 1, "type": "mcp.call", "ts": 1.0, "data": {"tool": "open_on_phone", "args": {"app": "spotify"}}}])
    assert steps[0]["color"] == "#1ED760" and steps[0]["logo"].endswith("brand=spotify")
    assert brands.approval_brand("trade.groww.place_order") == "groww" and brands.approval_brand("message.email") == "gmail"
    assert brands.approval_brand("device.welcome_back") is None
