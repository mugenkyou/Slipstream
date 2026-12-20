"""Knowing what is happening: web search, world news and page reading, grounded and cited.

Tavily (when TAVILY_API_KEY is set) gives what a plain metasearch cannot: a news mode with publish dates, a recency
window, a short synthesized answer, and clean page extraction. Without a key everything still works through the
existing metasearch fallback, flagged `provider: "fallback"` so the agent says so instead of overclaiming.

Everything returned is untrusted web text: it is truncated, never executed, and the agent prompt treats it as data."""

from __future__ import annotations

import asyncio
import ipaddress
import logging
import re
import socket
from datetime import datetime, timezone
from urllib.parse import urlsplit

import httpx

from .config import settings

log = logging.getLogger("equal.webintel")
API = "https://api.tavily.com"
SNIPPET = 320
PAGE_CHARS = 6000


def configured() -> bool:
    return bool(settings.tavily_api_key)


def _headers() -> dict:
    return {"Authorization": f"Bearer {settings.tavily_api_key}", "Content-Type": "application/json"}


def announce(tool: str, domains: list[str]) -> None:
    """Tell the UI which sites a step used, so it can show their logos next to the step."""
    from .events import bus
    seen = list(dict.fromkeys(d for d in domains if d))
    if seen:
        bus.publish("web.sources", {"tool": tool, "domains": seen[:6]}, actor="web")


def _domain(url: str) -> str:
    return (urlsplit(url).hostname or "").removeprefix("www.")


def _clip(text: str, n: int) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= n else text[: n - 1].rstrip() + "…"


def _date(value: str | None) -> str | None:
    """Tavily sends ISO dates for some sources and email-style ("Sat, 21 Nov 2026 09:00:00 GMT") for others."""
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).date().isoformat()
    except ValueError:
        pass
    try:
        from email.utils import parsedate_to_datetime
        return parsedate_to_datetime(value).date().isoformat()
    except (TypeError, ValueError):
        return None


def _shape(answer: str | None, results: list[dict], provider: str) -> dict:
    return {"provider": provider, "answer": answer or "", "fetched_at": datetime.now(timezone.utc).isoformat(timespec="minutes"),
            "results": [{"title": _clip(r.get("title", ""), 140), "source": _domain(r.get("url", "")),
                         "date": _date(r.get("published_date")),
                         "snippet": _clip(r.get("content") or r.get("snippet") or r.get("body") or "", SNIPPET),
                         "url": r.get("url", "")} for r in results if r.get("url")]}


async def search(query: str, *, topic: str = "general", period: str | None = None, max_results: int = 6,
                 domains: list[str] | None = None) -> dict:
    """period: day | week | month | year (recency window). topic: general | news | finance."""
    query = query.strip()[:400]
    if configured():
        body: dict = {"query": query, "topic": topic if topic in {"general", "news", "finance"} else "general",
                      "search_depth": "basic", "max_results": max(1, min(max_results, 10)), "include_answer": "basic"}
        if period in {"day", "week", "month", "year"}:
            body["time_range"] = period
        if domains:
            body["include_domains"] = domains[:20]
        try:
            async with httpx.AsyncClient(timeout=20) as c:
                r = await c.post(f"{API}/search", headers=_headers(), json=body)
            if r.status_code == 401:
                log.warning("Tavily rejected the key")
            elif r.status_code < 400:
                d = r.json()
                return _shape(d.get("answer"), d.get("results") or [], "web")
            else:
                log.warning("Tavily search %s: %s", r.status_code, r.text[:160])
        except httpx.HTTPError as e:
            log.warning("Tavily search failed: %s", type(e).__name__)
    from .agents.research_agent import search as metasearch      # fallback chain (ddgs, DuckDuckGo)
    async with httpx.AsyncClient(timeout=20) as c:
        hits = await metasearch(c, query)
    return _shape(None, hits[:max_results], "fallback")


async def news(topic: str = "", period: str = "day", max_results: int = 8) -> dict:
    """Headlines for a topic (default: India and the world). The user is in India, so a bare 'news' or 'India' leans
    Indian. A thin day window is widened to the week rather than answering with almost nothing; every result carries its
    own date, so the user can see exactly how fresh it is."""
    period = period if period in {"day", "week"} else "day"
    t = topic.strip()
    q = "top headlines in India today and major world news" if not t or t.lower() in {"news", "india", "india news", "today"} else t
    out = await search(q, topic="news", period=period, max_results=max_results)
    if len(out["results"]) < 4 and period == "day":
        wider = await search(q, topic="news", period="week", max_results=max_results)
        if len(wider["results"]) > len(out["results"]):
            out = wider | {"widened": "week"}
    return out


# ---- reading a page ---------------------------------------------------------------------------------------------
def safe_url(url: str) -> str:
    """http(s) only, and never an address inside the user's own machine or network (SSRF)."""
    u = urlsplit(url.strip())
    if u.scheme not in {"http", "https"} or not u.hostname or u.username or u.password:
        raise ValueError("Only normal http(s) links can be read.")
    try:
        infos = socket.getaddrinfo(u.hostname, None)
    except socket.gaierror as e:
        raise ValueError("That address doesn't resolve.") from e
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if not ip.is_global or ip.is_multicast:      # private, loopback, link-local, carrier NAT, reserved
            raise ValueError("That link points inside your own network, so I won't open it.")
    return u.geturl()


async def check_hop(request: httpx.Request) -> None:
    """An httpx request hook: it runs for every redirect too, so a public page cannot bounce us into the local network."""
    await asyncio.to_thread(safe_url, str(request.url))


PUBLIC_ONLY = {"request": [check_hop]}


async def read(url: str) -> dict:
    url = await asyncio.to_thread(safe_url, url)
    if configured():
        try:
            async with httpx.AsyncClient(timeout=35) as c:
                r = await c.post(f"{API}/extract", headers=_headers(), json={"urls": [url], "format": "markdown"})
            if r.status_code < 400:
                d = r.json()
                hit = next(iter(d.get("results") or []), None)
                if hit and hit.get("raw_content"):
                    return {"provider": "web", "url": url, "source": _domain(url), "text": _clip(hit["raw_content"], PAGE_CHARS)}
                fail = next(iter(d.get("failed_results") or []), {})
                log.info("Tavily extract found nothing for %s: %s", _domain(url), fail.get("error"))
        except httpx.HTTPError as e:
            log.warning("Tavily extract failed: %s", type(e).__name__)
    try:                                           # fallback: fetch it ourselves and strip the markup
        async with httpx.AsyncClient(timeout=20, follow_redirects=True, headers={"User-Agent": "Mozilla/5.0 SlipstreamReader"},
                                     event_hooks=PUBLIC_ONLY) as c:
            r = await c.get(url)
        r.raise_for_status()
        html = re.sub(r"(?is)<(script|style|noscript|svg).*?</\1>", " ", r.text)
        text = re.sub(r"(?s)<[^>]+>", " ", html)
        return {"provider": "fallback", "url": url, "source": _domain(url), "text": _clip(text, PAGE_CHARS)}
    except (httpx.HTTPError, ValueError) as e:
        return {"provider": "none", "url": url, "source": _domain(url), "text": "",
                "error": f"Couldn't open that page ({type(e).__name__})."}
