"""The agent harness is deterministic where it matters: validation, retry policy, side-effect safety, limits.
The model is scripted, so these run offline and identically every time."""

import asyncio

import pytest
import os
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace as NS

os.environ["DATA_DIR"] = tempfile.mkdtemp(prefix="slipstream_agent_")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import agent, db  # noqa: E402

SPECS = {
    "read_thing": {"description": "read", "readonly": True,
                   "schema": {"type": "object", "properties": {"q": {"type": "string"}}, "required": ["q"]}},
    "send_thing": {"description": "side effect", "readonly": False,
                   "schema": {"type": "object", "properties": {"to": {"type": "string"}}, "required": ["to"]}},
}


def call(cid, name, args):
    import json
    return NS(id=cid, function=NS(name=name, arguments=json.dumps(args)))


def model(*turns):
    """A scripted model: each turn is ('tools', [calls]) or ('say', text)."""
    it = iter(turns)

    async def chat(messages, tools):
        kind, val = next(it)
        msg = NS(content=val if kind == "say" else None, tool_calls=val if kind == "tools" else None)
        return NS(choices=[NS(message=msg)])
    return chat


@pytest.fixture(autouse=True)
def _restore_agent(monkeypatch):
    """run() below replaces these directly; a fake left behind made later security tests run nothing."""
    monkeypatch.setattr(agent, "_invoke", agent._invoke)
    monkeypatch.setattr(agent, "_specs", agent._specs)


def run(script, invoke, text="hi"):
    db.conn()
    agent._specs = SPECS
    calls = []

    async def fake_invoke(name, args):
        calls.append((name, args))
        return await invoke(name, args, len(calls))
    agent._invoke = fake_invoke
    out = asyncio.run(agent.run(text, chat=script))
    return out, calls


async def ok(name, args, n):
    return '{"ok": true}'


def test_picks_tool_then_answers():
    out, calls = run(model(("tools", [call("1", "read_thing", {"q": "rent"})]), ("say", "5000")), ok)
    assert calls == [("read_thing", {"q": "rent"})] and out["reply"] == "5000" and out["steps"] == 2 and not out["halted"]


def test_bad_arguments_are_rejected_before_running_and_corrected():
    out, calls = run(model(("tools", [call("1", "read_thing", {})]),                       # missing required q
                           ("tools", [call("2", "read_thing", {"q": "x"})]), ("say", "done")), ok)
    assert calls == [("read_thing", {"q": "x"})]            # the invalid call never reached the tool
    assert out["tools"][0]["failure"] == "schema_violation" and out["tools"][1]["ok"]


def test_unknown_tool_is_a_schema_violation_not_a_crash():
    out, calls = run(model(("tools", [call("1", "nope", {})]), ("say", "sorry")), ok)
    assert calls == [] and out["tools"][0]["failure"] == "schema_violation"


def test_transient_errors_retry_only_read_only_tools():
    async def flaky(name, args, n):
        if n < 3:
            raise ConnectionError("blip")
        return '{"ok": true}'
    out, calls = run(model(("tools", [call("1", "read_thing", {"q": "a"})]), ("say", "ok")), flaky)
    assert len(calls) == 3 and out["tools"][0]["ok"]                              # retried twice, then succeeded

    async def always(name, args, n):
        raise ConnectionError("blip")
    out, calls = run(model(("tools", [call("1", "send_thing", {"to": "raj"})]), ("say", "failed")), always)
    assert len(calls) == 1 and out["tools"][0]["failure"] == "transient"         # a send is NEVER auto-retried


def test_side_effect_is_never_repeated_with_the_same_arguments():
    out, calls = run(model(("tools", [call("1", "send_thing", {"to": "raj"})]),
                           ("tools", [call("2", "send_thing", {"to": "raj"})]), ("say", "sent once")), ok)
    assert len(calls) == 1 and out["tools"][1]["failure"] == "loop"


def test_same_read_repeated_three_times_halts_the_run():
    same = ("tools", [call("a", "read_thing", {"q": "x"})])
    out, calls = run(model(same, same, same, ("say", "I couldn't get further.")), ok)
    assert out["halted"] == "loop" and len(calls) == 2 and out["reply"]


def test_parallel_independent_calls_run_in_one_step():
    out, calls = run(model(("tools", [call("1", "read_thing", {"q": "a"}), call("2", "read_thing", {"q": "b"})]),
                           ("say", "both")), ok)
    assert {c[1]["q"] for c in calls} == {"a", "b"} and out["steps"] == 2


def test_step_limit_halts_with_an_honest_answer():
    turns = [("tools", [call(str(i), "read_thing", {"q": str(i)})]) for i in range(agent.MAX_STEPS)] + [("say", "partial")]
    out, calls = run(model(*turns), ok)
    assert out["halted"] == "steps" and out["reply"] == "partial"


def test_error_classification():
    import jsonschema
    assert agent.classify(ConnectionError()) == "transient"
    assert agent.classify(asyncio.TimeoutError()) == "timeout"
    assert agent.classify(jsonschema.ValidationError("x")) == "schema_violation"
    assert agent.classify(ValueError("x")) == "tool_error"
