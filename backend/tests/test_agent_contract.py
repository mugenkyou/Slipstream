"""Every role declares its contract, and the supervisor and recovery follow it."""

import asyncio
import json
import os
import sys
import tempfile
import typing
from pathlib import Path
from types import SimpleNamespace as NS

os.environ.setdefault("DATA_DIR", tempfile.mkdtemp(prefix="slipstream_contract_"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402

from app import agent, db, readiness, supervisor as sup  # noqa: E402
from app.agents import REGISTRY, Agent  # noqa: E402
from app.main import app  # noqa: E402


def test_contracts_are_complete_and_consistent():
    assert set(REGISTRY) == set(typing.get_args(sup.Role))          # the planner can name exactly these
    known = {i["id"] for i in readiness.report()}
    for name, a in REGISTRY.items():
        assert a.description and a.timeout_s > 0 and set(a.needs) <= known, name
        assert not a.retry or a.repeatable, name                    # never retry what must not run twice
        assert a.repeatable or a.changes, name                      # say what an unrepeatable role changes
    for name in ("comms", "browser", "phone", "pilot", "reminder"):
        assert not REGISTRY[name].repeatable and not REGISTRY[name].retry, name


def run_one(monkeypatch, runner, **spec):
    async def main():
        s = sup.Supervisor()
        s.start()
        monkeypatch.setitem(sup.REGISTRY, "research", Agent(runner, "test", **spec))

        async def synth(*_):
            return {"spoken": "", "agents": []}
        monkeypatch.setattr(s, "_synthesize", synth)
        plan = sup.Plan(language="en-IN", intent_english="x",
                        steps=[sup.PlanStep(id="s1", agent="research", title="r", instruction="r")])
        t = s.submit("x", plan=plan)
        await asyncio.gather(*s._tasks.values())
        return db.query("SELECT * FROM agent_runs WHERE task_id = ?", [t["id"]])[0]
    db.conn()
    return asyncio.run(main())


def test_a_stuck_agent_is_stopped_and_not_retried(monkeypatch):
    calls, stopped = [], []

    async def stuck(ctx):
        calls.append(1)
        try:
            await asyncio.sleep(30)
        except asyncio.CancelledError:
            stopped.append(1)
            raise
    run = run_one(monkeypatch, stuck, repeatable=True, retry=True, timeout_s=0.1)
    assert run["status"] == "FAILED" and "Timed out" in run["error"] and calls == [1] and stopped == [1]


def test_a_result_without_a_summary_is_a_failure(monkeypatch):
    async def empty(ctx):
        return {"items": []}
    assert run_one(monkeypatch, empty)["status"] == "FAILED"


def test_one_request_cannot_fan_out_without_limit(monkeypatch):
    ran = []

    async def invoke(name, args):
        ran.append(args)
        return "ok"
    monkeypatch.setattr(agent, "_invoke", invoke)
    monkeypatch.setattr(agent, "_specs", {"look": {"description": "d", "readonly": True,
                                                   "schema": {"type": "object"}}})
    monkeypatch.setattr(agent, "_provider", lambda: NS(name="openai"))
    db.conn()
    many = [NS(id=f"c{i}", function=NS(name="look", arguments=json.dumps({"n": i}))) for i in range(13)]
    turns = iter([NS(content=None, tool_calls=many), NS(content="stopped early", tool_calls=None)])

    async def chat(messages, tools):
        return NS(choices=[NS(message=next(turns))])
    out = asyncio.run(agent.run("look everywhere", chat=chat))
    assert out["halted"] == "tools" and ran == []


def test_catalog_says_what_is_missing():
    with TestClient(app) as c:
        rows = {r["role"]: r for r in c.get("/api/v1/agents/catalog").json()}
    assert set(rows) == set(REGISTRY) and "llm" in rows["research"]["missing"] and rows["memory"]["missing"] == []
