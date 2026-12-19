"""Find a YouTube channel's newest video without scraping a player or driving a browser.

Every channel has a public Atom feed (`/feeds/videos.xml?channel_id=...`) listing its uploads newest first. We resolve
the channel name to its id (the handle page, or a channel search), read the feed, and return the newest video's title,
date and watch link: about a second, deterministic, and it works the same for the phone and the laptop (the caller just
opens the link). We only ever build `https://www.youtube.com/watch?v=<11-char id>` links ourselves."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from urllib.parse import quote

import httpx

HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) SlipstreamFeed", "Accept-Language": "en-IN,en;q=0.9",
           "Cookie": "CONSENT=YES+1; SOCS=CAI"}
CHANNEL_ID = re.compile(r'"(?:channelId|externalId|browseId)"\s*:\s*"(UC[\w-]{22})"')
CANONICAL = re.compile(r'<link rel="canonical" href="https://www\.youtube\.com/channel/(UC[\w-]{22})"')
VIDEO_ID = re.compile(r"^[\w-]{11}$")
NS = {"a": "http://www.w3.org/2005/Atom", "yt": "http://www.youtube.com/xml/schemas/2015", "m": "http://search.yahoo.com/mrss/"}


async def _get(c: httpx.AsyncClient, url: str) -> str | None:
    try:
        r = await c.get(url)
        return r.text if r.status_code == 200 else None
    except httpx.HTTPError:
        return None


async def channel_id(c: httpx.AsyncClient, name: str) -> str | None:
    name = name.strip().lstrip("@")
    if re.fullmatch(r"UC[\w-]{22}", name):
        return name
    for url in (f"https://www.youtube.com/@{quote(name.replace(' ', ''))}",
                f"https://www.youtube.com/results?search_query={quote(name)}&sp=EgIQAg%253D%253D"):      # handle page, then channel search
        html = await _get(c, url)
        if html:
            m = CANONICAL.search(html) or CHANNEL_ID.search(html)
            if m:
                return m.group(1)
    return None


def same_name(asked: str, found: str) -> bool:
    """A resolved channel must plausibly be the one asked for (a wrong channel in a demo is worse than 'not found')."""
    from difflib import SequenceMatcher
    norm = lambda s: re.sub(r"[^a-z0-9]", "", s.lower())  # noqa: E731
    a, f = norm(asked), norm(found)
    return bool(a and f and (a in f or f in a or SequenceMatcher(None, a, f).ratio() >= 0.72))


async def latest(name: str, count: int = 1) -> dict:
    """{"channel", "videos": [{"title", "url", "published", "thumbnail"}]} newest first, or {"error": ...}."""
    async with httpx.AsyncClient(timeout=10, follow_redirects=True, headers=HEADERS) as c:
        cid = await channel_id(c, name)
        if not cid:
            return {"error": f"I couldn't find a YouTube channel called {name}."}
        feed = await _get(c, f"https://www.youtube.com/feeds/videos.xml?channel_id={cid}")
    if not feed:
        return {"error": "YouTube didn't return that channel's videos right now."}
    try:
        root = ET.fromstring(feed)
    except ET.ParseError:
        return {"error": "YouTube's video list couldn't be read."}
    videos = []
    for e in root.findall("a:entry", NS)[: max(1, min(count, 5))]:
        vid = (e.findtext("yt:videoId", default="", namespaces=NS) or "").strip()
        if not VIDEO_ID.match(vid):
            continue
        thumb = e.find("m:group/m:thumbnail", NS)
        videos.append({"title": (e.findtext("a:title", default="", namespaces=NS) or "").strip(),
                       "url": f"https://www.youtube.com/watch?v={vid}", "video_id": vid,
                       "published": (e.findtext("a:published", default="", namespaces=NS) or "")[:10],
                       "thumbnail": thumb.get("url") if thumb is not None else None})
    channel = (root.findtext("a:title", default=name, namespaces=NS) or name).strip()
    if not same_name(name, channel):
        return {"error": f"The closest channel I found was {channel}, which doesn't look like {name}, so I didn't open it."}
    return {"channel": channel, "channel_id": cid, "videos": videos} if videos else {"error": f"{channel} has no videos I can see."}


async def search(query: str, count: int = 4) -> list[dict]:
    """The top YouTube results for a query, best match first: [{"video_id","title","channel","length","url"}]. Empty when
    YouTube does not return a readable page. Nothing here picks a video: the caller shows the list to the user."""
    import json
    q = (query or "").strip()
    if not q:
        return []
    try:
        async with httpx.AsyncClient(timeout=8, follow_redirects=True, headers=HEADERS) as c:
            page = await _get(c, f"https://www.youtube.com/results?search_query={quote(q)}")
    except httpx.HTTPError:
        return []
    if not page:
        return []
    at = page.find("ytInitialData")
    start = page.find("{", at) if at >= 0 else -1
    if start < 0:
        return []
    try:
        data, _ = json.JSONDecoder().raw_decode(page[start:])
    except ValueError:
        return []
    found: list[dict] = []

    def walk(node) -> None:
        if len(found) >= count:
            return
        if isinstance(node, dict):
            r = node.get("videoRenderer")
            if isinstance(r, dict) and VIDEO_ID.match(str(r.get("videoId", ""))):
                title = "".join(x.get("text", "") for x in (r.get("title") or {}).get("runs", []))
                owner = "".join(x.get("text", "") for x in (r.get("ownerText") or {}).get("runs", []))
                length = (r.get("lengthText") or {}).get("simpleText", "")
                if title:
                    found.append({"video_id": r["videoId"], "title": title, "channel": owner, "length": length,
                                  "url": f"https://www.youtube.com/watch?v={r['videoId']}"})
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    walk(data)
    return found[:count]
