"""A request is one traceable record: attributed tool calls, truthful outcome, no repeated side effects, honest restarts."""

import asyncio
import json
import os
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

os.environ.setdefault("DATA_DIR", tempfile.mkdtemp(prefix="slipstream_lifecycle_"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402

from app import agent, db, recover, supervisor as sup, timeline  # noqa: E402
from app.agents import Agent  # noqa: E402
from app.events import bus, current_task  # noqa: E402
from app.main import app  # noqa: E402


def tool_call(cid, name, args):
    return NS(id=cid, function=NS(name=name, arguments=json.dumps(args)))


def model(*turns):
    it = iter(turns)

    async def chat(*_a, **_k):
        kind, val = next(it)
        if kind == "boom":
            raise ConnectionError("model is gone")
        return NS(choices=[NS(message=NS(content=val if kind == "say" else None,
                                         tool_calls=val if kind == "tools" else None))])
    return chat


SEND = {"send_thing": {"description": "sends", "readonly": False,
                       "schema": {"type": "object", "properties": {"to": {"type": "string"}}}}}


@pytest.fixture
def agent_path(monkeypatch):
    """Send every request down the agent loop with a scripted model."""
    from app import router
    monkeypatch.setattr(agent, "available", lambda: True)
    monkeypatch.setattr(agent, "_provider", lambda: NS(name="openai"))
    monkeypatch.setattr(router, "_is_fast", lambda u: False)

    def script(*turns):
        chat = model(*turns)
        monkeypatch.setattr(agent, "_chat", chat)
    return script


def ask(client, text="please look into the zzz gadgets for me"):
    r = client.post("/api/v1/tasks", json={"instruction": text, "source": "text"})
    assert r.status_code == 201, r.text
    return r.json()


def test_every_tool_call_in_a_request_is_attributed_to_it(agent_path):
    agent_path(("tools", [tool_call("c1", "my_devices", {})]), ("say", "Two devices."))
    with TestClient(app) as c:
        task = ask(c)
        t = c.get(f"/api/v1/tasks/{task['id']}/timeline").json()
    stages = [e["stage"] for e in t["entries"]]
    assert stages[0] == "task.created" and stages.index("tool.started") < stages.index("tool.completed")
    assert {e["task_id"] for e in t["entries"]} == {task["id"]}
    assert t["outcome"] == "completed" and not t["failures"]
    assert db.get("tasks", "id", task["id"])["status"] == "COMPLETED"


def test_a_failed_tool_is_not_reported_as_done(agent_path):
    agent_path(("tools", [tool_call("c1", "no_such_tool", {})]), ("say", "All done!"))
    with TestClient(app) as c:
        task = ask(c)
        t = c.get(f"/api/v1/tasks/{task['id']}/timeline").json()
    assert task["result"]["outcome"] == "failed"
    assert not [e for e in t["entries"] if e["stage"] == "tool.completed"]


def test_model_lost_after_acting_does_not_run_the_request_again(monkeypatch):
    runs = []

    async def invoke(name, args):
        runs.append(args)
        return "sent"
    monkeypatch.setattr(agent, "_invoke", invoke)
    monkeypatch.setattr(agent, "_specs", SEND)
    monkeypatch.setattr(agent, "_provider", lambda: NS(name="openai"))
    db.conn()
    chat = model(("tools", [tool_call("c1", "send_thing", {"to": "a"})]), ("boom", None))
    out = asyncio.run(agent.run("send it", chat=lambda m, t: chat()))
    assert out["halted"] == "model" and len(runs) == 1 and "did not repeat" in out["reply"]


def test_model_lost_before_acting_still_lets_the_rules_answer(monkeypatch):
    monkeypatch.setattr(agent, "_specs", SEND)
    monkeypatch.setattr(agent, "_provider", lambda: NS(name="openai"))
    db.conn()
    chat = model(("boom", None))
    with pytest.raises(ConnectionError):
        asyncio.run(agent.run("send it", chat=lambda m, t: chat()))


def test_a_request_interrupted_mid_turn_is_never_rerun():
    db.conn()
    from app import router
    tid = router.open_turn("send the report", "desktop", session_id="s1")
    ran = []
    recover.interrupted(lambda *a, **k: ran.append(a))
    assert not ran and db.get("tasks", "id", tid)["status"] == "FAILED"


def test_events_inside_a_request_name_it():
    db.conn()
    token = current_task.set("task_ctx")
    try:
        assert bus.publish("mcp.call", {"tool": "x"}, session_id="s")["task_id"] == "task_ctx"
    finally:
        current_task.reset(token)
    assert bus.publish("mcp.call", {"tool": "x"}, session_id="s")["task_id"] is None


def test_a_retry_that_worked_is_a_success():
    db.conn()
    for i, ok in enumerate((False, True)):
        bus.publish("mcp.call", {"tool": "t", "args": {"q": "a"}, "call_id": f"r{i}"}, task_id="task_retry", session_id="s")
        bus.publish("mcp.result", {"tool": "t", "call_id": f"r{i}", "ok": ok}, task_id="task_retry", session_id="s")
    assert timeline.outcome("task_retry") == "completed"


def test_a_stopped_request_is_not_recorded_as_done(agent_path, monkeypatch):
    async def stopped(*a, **k):
        return {"reply": "Stopped.", "tools": [], "steps": 1, "halted": "stopped"}
    monkeypatch.setattr(agent, "run", stopped)
    with TestClient(app) as c:
        task = ask(c)
    assert task["status"] == "CANCELLED" and task["result"]["outcome"] == "cancelled"


def test_desktop_job_keeps_its_unconfirmed_result_through_the_api(agent_path, monkeypatch):
    import time
    from app.pc import pilot, windows

    async def attempt(*args, **kwargs):
        return {"status": "unverified", "summary": "Please check the form.", "last_action": "click"}

    monkeypatch.setattr(windows, "available", lambda: True)
    monkeypatch.setattr(pilot, "run", attempt)
    agent_path(("tools", [tool_call("c1", "drive_pc_app", {"goal": "Inspect the form"})]))
    with TestClient(app) as c:
        task = ask(c)
        for _ in range(60):
            task = c.get(f"/api/v1/tasks/{task['id']}").json()
            if task["status"] in ("COMPLETED", "FAILED"):
                break
            time.sleep(0.05)
        assert task["result"]["outcome"] == "unconfirmed"
        assert task["result"]["spoken"] == "Please check the form."
        assert next(t for t in c.get("/api/v1/tasks").json() if t["id"] == task["id"])["outcome"] == "unconfirmed"


def test_a_question_card_belongs_to_the_request_that_asked():
    db.conn()
    from app import groww
    token = current_task.set("task_asking")
    try:
        assert groww._anchor_task("Which one?") == "task_asking"
    finally:
        current_task.reset(token)


def test_the_model_cannot_answer_a_choice_card_for_the_user(monkeypatch):
    db.conn()
    from app import approvals, mcp_tools, sessions
    row = {"id": db.new_id("apr"), "task_id": "task_card", "agent_id": None, "kind": "clarification",
           "action_type": "choose.option", "risk": "low", "title": "Which video?", "target": "", "payload": {},
           "options": [{"id": "1", "label": "one"}], "status": "pending", "decision": None,
           "created_at": db.now() + 60, "decided_at": None}
    db.insert("approvals", row)
    decided = []
    monkeypatch.setattr(approvals, "decide", lambda *a, **k: decided.append(a))
    assert "Not recorded" in mcp_tools.answer_approval(approval_id=row["id"], approve=True, choice="1") and not decided
    sessions.add_turn("user", "the first one", "desktop")
    db.update("approvals", "id", row["id"], {"created_at": db.now() - 1})
    assert mcp_tools.answer_approval(approval_id=row["id"], approve=True, choice="1") == "Done." and decided
    db.update("approvals", "id", row["id"], {"status": "cancelled"})


def test_outcome_and_reasons():
    db.conn()
    for ok in (True, False):
        bus.publish("mcp.result", {"tool": "t", "ok": ok, "result": "request timed out"}, task_id="task_mix", session_id="s")
    assert timeline.outcome("task_mix") == "partial"
    bus.publish("mcp.call", {"tool": "t", "call_id": "open"}, task_id="task_open", session_id="s")
    assert timeline.outcome("task_open") == "unconfirmed"
    assert timeline.explain("request timed out")["code"] == "timeout"


def _supervised(monkeypatch, roles, body):
    async def main():
        s = sup.Supervisor()
        s.start()
        for role, runner in roles.items():
            monkeypatch.setitem(sup.REGISTRY, role, Agent(runner, role))

        async def synth(task, plan, runs, results):
            return {"spoken": "", "agents": []}
        monkeypatch.setattr(s, "_synthesize", synth)
        return await body(s)
    db.conn()
    return asyncio.run(main())


def _plan(*roles):
    return sup.Plan(language="en-IN", intent_english="x",
                    steps=[sup.PlanStep(id=f"s{i}", agent=r, title=r, instruction=r) for i, r in enumerate(roles)])


async def _until(task_id, *statuses):
    for _ in range(200):
        row = db.get("tasks", "id", task_id)
        if row["status"] in statuses:
            return row
        await asyncio.sleep(0.02)
    raise AssertionError(row["status"])


def test_one_failed_agent_makes_the_result_partial(monkeypatch):
    async def good(ctx):
        return {"summary": "ok"}

    async def bad(ctx):
        raise sup.WorkerError("nope")

    async def body(s):
        t = s.submit("do both", plan=_plan("memory", "research"))
        return await _until(t["id"], "COMPLETED", "FAILED")
    row = _supervised(monkeypatch, {"memory": good, "research": bad}, body)
    assert row["status"] == "COMPLETED" and row["result"]["outcome"] == "partial"


def test_shutdown_is_not_recorded_as_the_user_cancelling(monkeypatch):
    async def slow(ctx):
        await asyncio.sleep(30)

    async def body(s):
        t = s.submit("long job", plan=_plan("comms"))
        await _until(t["id"], "RUNNING")
        await asyncio.sleep(0.1)
        await s.shutdown()
        return t["id"]
    tid = _supervised(monkeypatch, {"comms": slow}, body)
    assert db.get("tasks", "id", tid)["status"] == "RUNNING"
    ok, why = recover.judge(db.get("tasks", "id", tid))
    assert not ok and "comms" in why                      # an action that had started is still never repeated
    db.update("tasks", "id", tid, {"status": "FAILED"})


def test_cancel_before_start_never_runs(monkeypatch):
    ran = []

    async def runner(ctx):
        ran.append(1)
        return {"summary": "ran"}

    async def body(s):
        t = s.submit("stop me", plan=_plan("memory"))
        s._tasks.pop(t["id"], None)                       # as if the coroutine were not scheduled yet
        assert s.cancel(t["id"])
        await asyncio.sleep(0.2)
        return t["id"]
    tid = _supervised(monkeypatch, {"memory": runner}, body)
    assert db.get("tasks", "id", tid)["status"] == "CANCELLED" and not ran
