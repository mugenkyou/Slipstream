"""Every step gets a logo: known brand, the site's own icon (fetched once, only for sites actually seen), or a letter tile."""

import io
import os
import sys
import tempfile
from pathlib import Path

os.environ["DATA_DIR"] = tempfile.mkdtemp(prefix="slipstream_logos_")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402
from PIL import Image  # noqa: E402

from app import brands, db, logos, sessions  # noqa: E402
from app.events import bus  # noqa: E402


def _png():
    out = io.BytesIO()
    Image.new("RGBA", (32, 32), (226, 55, 68, 255)).save(out, "PNG")
    return out.getvalue()


def test_brand_keys_cover_known_sites_unknown_sites_and_unknown_apps():
    assert brands.site_brand("en.wikipedia.org") == "wikipedia" and brands.site_brand("www.youtube.com") == "youtube"
    assert brands.site_brand("www.thehindu.com") == "site:thehindu.com"
    assert brands.step_info("read_page", {"url": "https://www.thehindu.com/news/x"})["brand"] == "site:thehindu.com"
    assert brands.step_info("read_page", {"url": "https://en.wikipedia.org/wiki/India"})["brand"] == "wikipedia"
    assert brands.step_info("open_on_phone", {"app": "Zomato"})["brand"] == "zomato"
    assert brands.step_info("open_on_phone", {"app": "MyFancyApp"})["brand"] == "app:MyFancyApp"       # still gets a tile
    assert brands.style("site:thehindu.com")["logo"] == "/api/v1/logo?domain=thehindu.com"
    assert brands.style("app:MyFancyApp")["logo"] == "/api/v1/logo?name=MyFancyApp"
    assert brands.style("wikipedia")["logo"] == "/api/v1/logo?brand=wikipedia" and brands.style("wikipedia")["color"] == "#000000"


def test_letter_tile_and_color_are_stable():
    assert logos.hash_color("thehindu") == logos.hash_color("TheHindu")
    assert b">T<" in logos.monogram("thehindu") and logos.monogram("x").startswith(b"<svg")


def test_sources_attach_to_the_step_that_used_them():
    ev = [{"seq": 1, "type": "mcp.call", "ts": 1.0, "data": {"tool": "world_news", "args": {}}},
          {"seq": 2, "type": "web.sources", "ts": 1.2, "data": {"tool": "world_news", "domains": ["thehindu.com", "en.wikipedia.org", "apnews.com"]}},
          {"seq": 3, "type": "mcp.result", "ts": 1.5, "data": {"tool": "world_news", "ok": True, "ms": 900}}]
    step = brands.activity(ev)[0]
    assert [s["domain"] for s in step["sources"]] == ["thehindu.com", "en.wikipedia.org", "apnews.com"]
    assert step["sources"][1]["brand"] == "wikipedia" and step["sources"][0]["logo"].startswith("/api/v1/logo?domain=")


def test_logo_endpoint_fetches_only_seen_sites_once_and_falls_back_to_a_tile(monkeypatch):
    from app.main import app
    db.conn()
    calls = []

    async def fake_fetch(domain):
        calls.append(domain)
        return _png()
    monkeypatch.setattr(logos, "fetch", fake_fetch)
    bus.publish("web.sources", {"tool": "world_news", "domains": ["thehindu.com"]}, actor="web", session_id=sessions.current_id())
    with TestClient(app) as c:
        h = {"X-Equal-Token": os.getenv("APP_TOKEN", "")} if os.getenv("APP_TOKEN") else {}
        unseen = c.get("/api/v1/logo?domain=never-seen.example.org", headers=h)
        assert unseen.headers["content-type"].startswith("image/svg") and calls == []        # not in activity: no fetch, a tile
        first = c.get("/api/v1/logo?domain=thehindu.com", headers=h)
        again = c.get("/api/v1/logo?domain=thehindu.com", headers=h)
        assert first.headers["content-type"] == "image/png" and first.content == again.content and calls == ["thehindu.com"]
        assert logos.cached_color("thehindu.com") == "#E23744"                               # taken from the icon itself
        tile = c.get("/api/v1/logo?name=Zomato", headers=h)
        assert tile.headers["content-type"].startswith("image/svg") and b">Z<" in tile.content
        bad = c.get("/api/v1/logo?domain=localhost", headers=h)
        assert bad.headers["content-type"].startswith("image/svg")                           # not even a valid domain


def test_internal_addresses_are_never_fetched(monkeypatch):
    import asyncio
    db.conn()
    bus.publish("web.sources", {"tool": "world_news", "domains": ["intranet.corp.example"]}, actor="web", session_id=sessions.current_id())

    def refuse(url):
        raise ValueError("inside your network")
    monkeypatch.setattr(logos.webintel, "safe_url", refuse)
    data, mime = asyncio.run(logos.icon("intranet.corp.example"))
    assert mime == "image/svg+xml" and data.startswith(b"<svg")                              # tile, nothing was requested
