"""Browser Use runs model-written code, so it is off unless chosen and web jobs use the agent checked per action."""
import asyncio

from app import browser_use_runner, mcp_tools
from app.agents import browser_agent, webjob_agent
from app.config import settings


def test_browser_use_is_off_by_default():
    assert settings.browser_use_code is False
    assert "switched off" in asyncio.run(browser_use_runner.run("open the news"))


def test_a_background_web_job_uses_the_gated_agent(monkeypatch):
    async def gated(ctx):
        return {"summary": "gated"}

    def never(*a, **k):
        raise AssertionError("Browser Use must not run")

    monkeypatch.setattr(browser_agent, "run", gated)
    monkeypatch.setattr(browser_use_runner, "run", never)
    assert asyncio.run(webjob_agent.run(None)) == {"summary": "gated"}


def test_the_browser_tool_submits_to_the_gated_agent(monkeypatch):
    plans = []
    monkeypatch.setattr(mcp_tools.supervisor, "submit", lambda text, **kw: plans.append(kw["plan"]) or {"id": "task_x"})
    out = asyncio.run(mcp_tools.open_on_laptop("compare two flights and tell me the cheaper one"))
    assert "task_x" in out and [s.agent for s in plans[0].steps] == ["browser"]
