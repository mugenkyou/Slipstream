"""Phone agent against a simulated phone (no device needed): look -> decide -> act loop, risky-tap approval,
sensitive-field refusal, and a clean failure when the phone is offline."""

import asyncio
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import approvals, db, phone, seed  # noqa: E402
from app import llm as llm_pkg  # noqa: E402
from app.agents import phone_agent  # noqa: E402
from app.agents.base import WorkerContext, WorkerError  # noqa: E402
from app.events import bus  # noqa: E402

@pytest.fixture(autouse=True)
def isolated_phone_database(tmp_path, monkeypatch):
    monkeypatch.setattr(db.settings, "db_path", tmp_path / "phone.sqlite")
    monkeypatch.setattr(db, "_conn", None)
    try:
        yield
    finally:
        if db._conn is not None:
            db._conn.close()


SCREENS = {
    "self": {"package": "ai.equal.companion", "nodes": [{"i": 0, "cls": "Button", "text": "Approve", "clickable": True}]},
    "home": {"package": "com.android.launcher", "nodes": [{"i": 0, "cls": "TextView", "text": "YouTube", "clickable": True}]},
    "results": {"package": "com.google.android.youtube", "nodes": [
        {"i": 0, "cls": "EditText", "text": "arijit singh songs", "editable": True},
        {"i": 1, "cls": "ViewGroup", "desc": "Tum Hi Ho - Arijit Singh - 4 minutes, 22 seconds", "clickable": True},
        {"i": 2, "cls": "Button", "desc": "Share", "clickable": True}]},
    "playing": {"package": "com.google.android.youtube", "nodes": [
        {"i": 0, "cls": "ImageView", "desc": "Pause video", "clickable": True},
        {"i": 1, "cls": "TextView", "text": "Tum Hi Ho"}]},
}


class FakePhone:
    def __init__(self):
        self.screen = "home"
        self.log = []

    async def serve(self):
        q = bus.subscribe("*")
        while True:
            ev = await q.get()
            if ev["type"] != "phone.command":
                continue
            d = ev["data"]
            self.log.append(d["op"])
            if d["op"] == "snapshot":
                data = SCREENS[self.screen]
            elif d["op"] == "home":
                self.screen = "home" if not getattr(self, "stuck", False) else self.screen; data = {}
            elif d["op"] == "search_in_app":
                self.screen = "results"; data = {}
            elif d["op"] == "tap" and self.screen == "results" and d["args"]["index"] == 1:
                self.screen = "playing"; data = {"tapped": True}
            else:
                data = {}
            phone.result(d["cmd_id"], {"cmd_id": d["cmd_id"], "ok": True, "data": data})


class ScriptLLM:
    name = "fake"

    def __init__(self, script):
        self.script = list(script)

    def configured(self):
        return True

    async def text(self, prompt, tier):
        return ""

    async def json(self, prompt, model, tier):
        return model(**self.script.pop(0))


def run(coro):
    return asyncio.run(coro)


def make_ctx(goal):
    db.conn(); seed.seed(force=True)
    task = {"id": db.new_id("task"), "instruction": goal, "language": "te-IN"}
    run_row = {"id": db.new_id("agt"), "task_id": task["id"], "role": "phone", "title": "Play on YouTube",
               "instruction": goal, "status": "RUNNING"}
    db.insert("tasks", {"id": task["id"], "instruction": goal, "language": "te-IN", "source": "voice", "status": "RUNNING",
                        "created_at": db.now(), "updated_at": db.now()})
    db.insert("agent_runs", {**run_row, "step_id": "s1", "depends_on": [], "created_at": db.now()})
    return WorkerContext(task, run_row, {}, {})


def test_plays_first_result_on_youtube():
    async def go():
        fp = FakePhone()
        server = asyncio.create_task(fp.serve())
        await asyncio.sleep(0)  # phone connects before any command is sent
        phone.hello({"model": "Pixel sim", "hands": True})
        llm_pkg.llm.providers = [ScriptLLM([
            {"thought": "Search YouTube directly", "action": "search_in_app", "app": "youtube", "query": "arijit singh songs"},
            {"thought": "First result is Tum Hi Ho", "action": "tap", "index": 1},
            {"thought": "Video is playing", "action": "done", "text": "Playing Tum Hi Ho by Arijit Singh"},
        ])]
        out = await phone_agent.run(make_ctx("YouTube lo Arijit Singh songs pettu"))
        server.cancel()
        assert out["summary"] == "Playing Tum Hi Ho by Arijit Singh"
        assert fp.log == ["snapshot", "search_in_app", "snapshot", "tap", "snapshot"]
    run(go())


def test_risky_tap_needs_approval_and_decline_is_respected():
    async def go():
        fp = FakePhone(); fp.screen = "results"
        server = asyncio.create_task(fp.serve())
        await asyncio.sleep(0)  # phone connects before any command is sent
        phone.hello({"model": "Pixel sim", "hands": True})
        llm_pkg.llm.providers = [ScriptLLM([
            {"thought": "Share the video", "action": "tap", "index": 2},
            {"thought": "User declined, stop", "action": "done", "text": "Not shared"},
        ])]
        q = bus.subscribe("*")

        async def decline():
            while True:
                ev = await q.get()
                if ev["type"] == "approval.requested":
                    approvals.decide(ev["data"]["id"], False)
                    return ev["data"]
        asked = asyncio.create_task(decline())
        out = await phone_agent.run(make_ctx("share this video"))
        server.cancel()
        a = await asked
        assert a["action_type"] == "phone.tap" and "Share" in a["title"]
        assert "tap" not in fp.log, "declined tap must not be sent to the phone"
        assert out["summary"] == "Not shared"
    run(go())


def test_offline_phone_fails_cleanly():
    phone._device.update(online=False, last_seen=0)
    try:
        run(phone_agent.run(make_ctx("open youtube")))
        raise AssertionError("should fail")
    except WorkerError as e:
        assert "isn't connected" in str(e)


def test_phone_agent_never_taps_inside_line_but_leaves_it_and_carries_on():
    async def go():
        fp = FakePhone(); fp.screen = "self"                     # every phone task starts on the Slipstream app itself
        server = asyncio.create_task(fp.serve())
        await asyncio.sleep(0)
        phone.hello({"model": "Pixel sim", "hands": True})
        llm_pkg.llm.providers = [ScriptLLM([
            {"thought": "Tap on screen", "action": "tap", "index": 0},                      # would be inside Slipstream
            {"thought": "Now on the home screen: done for this test", "action": "done", "text": "Left Slipstream, carried on"},
        ])]
        out = await phone_agent.run(make_ctx("call dad"))
        server.cancel()
        assert "home" in fp.log and "tap" not in fp.log                                     # it left; it never tapped inside
        assert out["summary"] == "Left Slipstream, carried on"
    run(go())


def test_phone_agent_fails_honestly_if_it_cannot_leave_line():
    async def go():
        fp = FakePhone(); fp.screen = "self"; fp.stuck = True     # home does nothing: still inside Slipstream
        server = asyncio.create_task(fp.serve())
        await asyncio.sleep(0)
        phone.hello({"model": "Pixel sim", "hands": True})
        llm_pkg.llm.providers = [ScriptLLM([
            {"thought": "Tap", "action": "tap", "index": 0},
            {"thought": "Tap again", "action": "tap", "index": 0},
        ])]
        with pytest.raises(WorkerError) as e:
            await phone_agent.run(make_ctx("call dad"))
        server.cancel()
        assert "Nothing was done" in str(e.value) and "tap" not in fp.log
    run(go())
