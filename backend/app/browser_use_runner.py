"""Run Browser Use with a reusable Chromium process on the backend's machine."""

from __future__ import annotations

import asyncio
import logging
import os
from tempfile import TemporaryDirectory
from typing import TYPE_CHECKING

from . import default_browser, risk
from .config import settings
from .redact import redact

if TYPE_CHECKING:
    from browser_use import Browser

log = logging.getLogger("equal.browser_use")
_browsers: dict[bool, Browser] = {}
_browser_locks = {False: asyncio.Lock(), True: asyncio.Lock()}
FAILURE = "The browser ran into a problem"

GUARD = ("\n\nRules: never enter passwords, OTPs or card/UPI details; never pay, buy, send messages, delete anything "
         "or submit forms. If the goal needs one of those, stop and say what is needed. Stop as soon as the goal is "
         "reached and reply with one short sentence about what is on screen.")


def _make_llm():
    from browser_use import ChatOpenAI
    if settings.openai_api_key:
        if settings.openai_low_usage:
            return ChatOpenAI(model=settings.openai_fast_model, api_key=settings.openai_api_key)
        return ChatOpenAI(model=os.getenv("BROWSER_USE_MODEL", "gpt-4.1-mini"), api_key=settings.openai_api_key)
    if settings.compat_api_key and settings.compat_base_url:
        return ChatOpenAI(model=settings.compat_fast_model or settings.compat_smart_model,
                          api_key=settings.compat_api_key, base_url=settings.compat_base_url)
    try:  # Claude on Bedrock, if browser-use's Bedrock wrapper is available in this version
        from browser_use import ChatAnthropicBedrock  # type: ignore
        return ChatAnthropicBedrock(model=settings.bedrock_fast_model, aws_region=settings.aws_region)
    except Exception:
        return None


async def _browser(headless: bool) -> Browser:
    if headless not in _browsers:
        from browser_use import Browser

        executable_path = default_browser.chromium() if os.name == "nt" else None
        if not executable_path and os.getenv("PLAYWRIGHT_BROWSERS_PATH"):
            from playwright.async_api import async_playwright

            async with async_playwright() as playwright:
                executable_path = playwright.chromium.executable_path
        _browsers[headless] = Browser("chromium", headless=headless, keep_alive=True,
                                      executable_path=executable_path,
                                      block_ip_addresses=settings.app_env == "production")
    return _browsers[headless]


async def run(task: str, max_steps: int = 15, headless: bool = False) -> str:
    if not settings.browser_use_code:
        return f"{FAILURE}: Browser Use is switched off (BROWSER_USE_CODE=0)."
    try:
        from browser_use import Agent
    except ImportError:
        return f"{FAILURE}: Browser Use is unavailable."
    headless = headless or settings.browser_headless
    # Browser Use 1.0 carries out its steps by running Python on this PC, while reading untrusted web pages. GUARD is
    # only a request to the model, so the user sees the goal and says Yes first.
    try:
        await risk.authorize(risk.classify_code_run("browser_agent", task), {"task": task}, application="Browser agent (runs code on this PC)", target="this PC",
                             title="Let the browser agent work on this PC?")
    except risk.Refused as e:
        return f"{FAILURE}: {e}"
    try:
        llm = _make_llm()
        if llm is None:
            return f"{FAILURE}: no model is configured."
        # The SDK permits one Agent at a time on each warm browser.
        async with _browser_locks[headless]:
            browser = await _browser(headless)
            with TemporaryDirectory(prefix="slipstream-browser-") as workspace:
                async with Agent(task=task + GUARD, llm=llm, browser=browser, workspace=workspace,
                                 judge=not settings.openai_low_usage) as agent:
                    result = await agent.run(max_steps=max_steps, timeout=120)
        if result.is_done() and result.success is not False and result.final_result():
            return redact(result.final_result())
        return f"{FAILURE}: {result.error or result.final_result() or result.status}."
    except default_browser.BrowserError as e:
        return f"{FAILURE}: {e}"
    except Exception:
        log.exception("browser-use failed")
        return f"{FAILURE}. See the backend logs for details."


async def warmup() -> None:
    if not settings.browser_use_code:
        return
    try:
        async with _browser_locks[True]:
            await (await _browser(True)).start()
    except Exception:
        log.exception("browser-use warm-up failed")


async def shutdown() -> None:
    for headless, lock in _browser_locks.items():
        async with lock:
            browser = _browsers.pop(headless, None)
            if browser is not None:
                try:
                    await browser.stop()
                except Exception:
                    log.exception("browser-use failed to stop Chromium")
