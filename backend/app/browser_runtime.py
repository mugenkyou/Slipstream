"""Browser execution environments (PRD 5): a visible local Chromium, or an AWS Bedrock AgentCore managed
browser session (cloud computer with a live-view URL). Both expose a Playwright `Page`, so the agent
logic is identical — laptop and cloud environments are interchangeable (PRD 18.3)."""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from typing import AsyncIterator

from .config import settings

log = logging.getLogger("equal.browser")

_sem = asyncio.Semaphore(settings.max_browser_workers)
_pw = None
_local_browser = None
_local_context = None
_lock = asyncio.Lock()


class BrowserHandle:
    def __init__(self, page, mode: str, live_view_url: str | None = None, session_id: str | None = None):
        self.page = page
        self.mode = mode
        self.live_view_url = live_view_url
        self.session_id = session_id


async def _playwright():
    global _pw
    if _pw is None:
        from playwright.async_api import async_playwright
        _pw = await async_playwright().start()
    return _pw


async def _local_ctx():
    global _local_browser, _local_context
    async with _lock:
        if _local_browser is None or not _local_browser.is_connected():
            pw = await _playwright()
            opts = {"headless": settings.browser_headless,
                    "args": ["--start-maximized", "--disable-blink-features=AutomationControlled"]}
            try:
                _local_browser = await pw.chromium.launch(**opts)
            except Exception:                     # the installed app ships no Chromium: every Windows PC has Edge
                _local_browser = await pw.chromium.launch(channel="msedge", **opts)
            _local_context = None
        if _local_context is None:
            _local_context = await _local_browser.new_context(viewport={"width": 1280, "height": 800},
                                                              locale="en-IN", timezone_id="Asia/Kolkata")
        return _local_context


@asynccontextmanager
async def open_browser(mode: str | None = None) -> AsyncIterator[BrowserHandle]:
    mode = mode or settings.browser_mode
    async with _sem:
        if mode == "agentcore":
            async with _agentcore() as handle:
                yield handle
            return
        ctx = await _local_ctx()
        page = await ctx.new_page()
        try:
            yield BrowserHandle(page, "local")
        finally:
            try:
                await page.close()
            except Exception:
                pass


@asynccontextmanager
async def _agentcore() -> AsyncIterator[BrowserHandle]:
    from bedrock_agentcore.tools.browser_client import BrowserClient

    client = BrowserClient(region=settings.aws_region)
    await asyncio.to_thread(client.start, identifier=settings.agentcore_browser_id, session_timeout_seconds=900)
    browser = None
    try:
        ws_url, headers = client.generate_ws_headers()
        live = None
        try:
            live = client.generate_live_view_url(expires=900)
        except Exception as e:  # live view is a nice-to-have
            log.warning("AgentCore live view URL unavailable: %s", e)
        pw = await _playwright()
        browser = await pw.chromium.connect_over_cdp(ws_url, headers=headers)
        context = browser.contexts[0] if browser.contexts else await browser.new_context()
        page = context.pages[0] if context.pages else await context.new_page()
        yield BrowserHandle(page, "agentcore", live, getattr(client, "session_id", None))
    finally:
        if browser:
            try:
                await browser.close()
            except Exception:
                pass
        await asyncio.to_thread(client.stop)


async def shutdown() -> None:
    global _pw, _local_browser, _local_context
    try:
        if _local_browser:
            await _local_browser.close()
        if _pw:
            await _pw.stop()
    except Exception:
        pass
    _pw = _local_browser = _local_context = None
