"""Outbound fetches stay on the public internet, and the access token stays out of the logs."""
import asyncio
import logging
import socket

import httpx
import pytest

from app import brands, origin_guard, slipstream, webintel
from app.agents import research_agent
from app.config import settings


def _resolve(host, *_):
    address = "93.184.216.34" if host == "public.example" else "127.0.0.1" if host in ("localhost", "127.0.0.1") else "100.64.0.9"
    return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, 0))]


def test_a_redirect_from_a_public_page_into_this_pc_is_refused(monkeypatch):
    monkeypatch.setattr(webintel.socket, "getaddrinfo", _resolve)
    reached = []

    def server(request):
        reached.append(request.url.host)
        return httpx.Response(302, headers={"location": "http://127.0.0.1:8080/api/v1/knowledge/export.md"})

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(server), follow_redirects=True, event_hooks=webintel.PUBLIC_ONLY) as c:
            await c.get("http://public.example/page")

    with pytest.raises(ValueError):
        asyncio.run(go())
    assert reached == ["public.example"]


def test_carrier_nat_addresses_count_as_inside(monkeypatch):
    monkeypatch.setattr(webintel.socket, "getaddrinfo", _resolve)
    with pytest.raises(ValueError):
        webintel.safe_url("http://router.example/")


def test_the_token_is_masked_in_request_logs(monkeypatch):
    record = logging.LogRecord("uvicorn.access", logging.INFO, "", 0, '%s - "%s %s"', ("1.2.3.4", "GET", "/api/v1/stream?token=s3cret&x=1"), None)
    origin_guard.HideToken().filter(record)
    assert "s3cret" not in record.getMessage() and "token=***&x=1" in record.getMessage()
    monkeypatch.setattr(settings, "app_token", "right-one")
    assert origin_guard.token_ok("right-one") and not origin_guard.token_ok("wrong") and not origin_guard.token_ok(None)


def test_a_step_names_the_site_it_was_given(monkeypatch):
    monkeypatch.setitem(brands.TOOLS, "demo", ("Searching {site}", None))
    assert brands.step_info("demo", {"site": "Zomato"})["label"] == "Searching Zomato"
    assert brands.step_info("demo", {"url": "https://example.org/a"})["label"].startswith("Searching example")


@pytest.mark.parametrize("target", [r"C:\Windows\System32\calc.exe", "file:///C:/x.bat", "--gpu-launcher=cmd", "calc", "ms-settings:"])
def test_only_web_links_are_opened_on_the_pc(monkeypatch, target):
    import webbrowser
    opened = []
    monkeypatch.setattr(webbrowser, "open", lambda u, *a, **k: opened.append(u))
    monkeypatch.setattr(slipstream, "relay_ready", lambda: False)
    assert slipstream.open_url(target) is False and opened == []


def test_research_will_not_fetch_a_private_address(monkeypatch):
    monkeypatch.setattr(webintel.socket, "getaddrinfo", _resolve)

    async def go():
        async with httpx.AsyncClient() as c:
            await research_agent.fetch_text(c, "http://127.0.0.1:8080/health")

    with pytest.raises(ValueError):            # the agent's read() turns any error into an empty page
        asyncio.run(go())
