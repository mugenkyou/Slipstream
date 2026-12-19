"""Cross-device flow: phone asks for work on the (closed) laptop -> queued with the session's conversation ->
laptop comes online -> approval card -> approved -> runs targeted at the desktop. Plus: MCP calls are traced into
the session."""

import asyncio
import json
import os
import sys
import tempfile
from pathlib import Path

os.environ["DATA_DIR"] = tempfile.mkdtemp(prefix="slipstream_xdev_")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import db, devices, sessions  # noqa: E402
from app import llm as llm_pkg  # noqa: E402
from app import approvals  # noqa: E402
from app.events import bus  # noqa: E402
from app.supervisor import Plan  # noqa: E402


class AnswerLLM:
    name = "fake"

    def configured(self):
        return True

    async def text(self, prompt, tier):
        return ""

    async def json(self, prompt, model, tier):
        if model is not Plan:
            return model()          # memory extraction etc.: nothing durable
        assert "Context from when you asked" in prompt.user   # the queued conversation reaches the planner
        assert "travelling" in prompt.user
        return model(language="en-IN", intent_english="report", direct_answer="Report saved on your laptop.", steps=[])


def test_queue_for_offline_laptop_then_approve_when_it_wakes():
    async def go():
        db.conn()
        from app import knowledge
        knowledge.init()
        db.execute("DELETE FROM commitments")      # other test files share this process's DB
        db.execute("UPDATE tasks SET status = 'CANCELLED' WHERE status = 'WAITING_DEVICE'")
        llm_pkg.llm.providers = [AnswerLLM()]
        from app import mcp_tools
        devices.hello("phone", {"model": "Pixel"})
        devices.set_active("phone")
        sessions.add_turn("user", "I'm travelling; prepare the Atlas weekly report on my PC tonight", "phone")

        out = json.loads(mcp_tools.do_on_device(device="laptop", instruction="Prepare the Atlas weekly report"))
        assert out["status"] == "queued" and out["device"] == "desktop"
        t = db.get("tasks", "id", out["task_id"])
        assert t["status"] == "WAITING_DEVICE" and t["origin_device"] == "phone"
        assert "travelling" in t["result"]["queued_context"]

        q = bus.subscribe("*")
        devices.hello("desktop", {"name": "Laptop"})          # laptop opened
        ask = None
        while ask is None:
            ev = await asyncio.wait_for(q.get(), 5)
            if ev["type"] == "approval.requested" and ev["data"]["action_type"] == "device.welcome_back":
                ask = ev["data"]
        assert "desktop" in ask["title"] and "Atlas" in ask["payload"]["message"]
        assert ask["options"][0]["id"] == "all" and any(o["label"].startswith("Start with") for o in ask["options"])
        approvals.decide(ask["id"], True, choice="all")

        new = None
        for _ in range(100):
            await asyncio.sleep(0.05)
            rows = db.query("SELECT * FROM tasks WHERE target_device = 'desktop' AND origin_device = 'phone' AND source = 'pending' AND status != 'CANCELLED'")
            if rows and rows[0]["status"] == "COMPLETED":
                new = rows[0]
                break
        assert new is not None, "approved queued task should run on the desktop"
        assert new["origin_device"] == "phone" and new["session_id"] == t["session_id"]

        trace = db.query("SELECT type FROM events WHERE session_id = ?", [t["session_id"]])
        types = {r["type"] for r in trace}
        assert {"mcp.call", "mcp.result", "task.queued", "device.online", "approval.requested", "session.turn"} <= types
    asyncio.run(go())
