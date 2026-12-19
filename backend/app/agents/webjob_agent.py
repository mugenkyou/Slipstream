"""Background web job: browser-use in a HEADLESS browser that works while the user does something else and reports
back (e.g. "find the cheapest Hyderabad–Bengaluru flight on Friday", "collect today's Sensex movers")."""

from __future__ import annotations

from .. import browser_use_runner
from ..config import settings
from . import browser_agent
from .base import WorkerContext, WorkerError


async def run(ctx: WorkerContext) -> dict:
    if not settings.browser_use_code:                       # the click-and-type agent, checked action by action
        return await browser_agent.run(ctx)
    ctx.op("Working in a background browser")
    result = await browser_use_runner.run(ctx.instruction, headless=True, max_steps=25)
    if result.startswith(browser_use_runner.FAILURE):
        raise WorkerError(result)
    ctx.tool("browser_use.headless", ctx.instruction[:200], result[:300])
    return {"summary": result, "mode": "headless"}
