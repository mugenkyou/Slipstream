"""A logo for anything the agent touches.

Order of preference:
  1. a known brand's logo (local files, see brands.py)
  2. the website's own icon: fetched ONCE by the server from that site (never from a third-party icon service, so
     which sites you read stays between you and them), checked, resized to 64 px and cached in data/logos
  3. a clean letter tile in a color derived from the name

Safety: only domains that actually appeared in this session's activity (search results, pages read) can be fetched,
private/internal addresses are refused, and only real images up to 200 KB are kept."""

from __future__ import annotations

import colorsys
import hashlib
import io
import logging
import re
from pathlib import Path

import httpx

from . import db, webintel
from .config import settings

log = logging.getLogger("equal.logos")
DOMAIN_RE = re.compile(r"^(?:[a-z0-9](?:[a-z0-9\-]{0,61}[a-z0-9])?\.)+[a-z]{2,24}$")
MAX_BYTES = 200_000
SIZE = 64


def _dir() -> Path:
    d = Path(settings.data_dir) / "logos"
    d.mkdir(parents=True, exist_ok=True)
    return d


def hash_color(name: str) -> str:
    """A pleasant, stable color for a name (for letter tiles and as the light color before an icon is cached)."""
    h = int(hashlib.sha1(name.lower().encode()).hexdigest()[:6], 16) / 0xFFFFFF
    r, g, b = colorsys.hls_to_rgb(h, 0.42, 0.62)
    return "#%02X%02X%02X" % (int(r * 255), int(g * 255), int(b * 255))


def monogram(name: str) -> bytes:
    letter = next((c for c in name.strip().upper() if c.isalnum()), "?")
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><rect width="64" height="64" rx="14" fill="{hash_color(name)}"/>'
           f'<text x="32" y="43" text-anchor="middle" font-family="Helvetica,Arial,sans-serif" font-size="34" font-weight="700" fill="#fff">{letter}</text></svg>')
    return svg.encode()


def seen_domain(domain: str) -> bool:
    """Only domains that appeared in recent activity may be fetched (so the endpoint can't be used to probe arbitrary hosts)."""
    since = db.now() - 6 * 3600
    return bool(db.query("SELECT 1 FROM events WHERE type = 'web.sources' AND ts > ? AND data LIKE ? LIMIT 1",
                         [since, f'%"{domain}"%']))


def dominant_color(png: bytes) -> str | None:
    try:
        from PIL import Image
        im = Image.open(io.BytesIO(png)).convert("RGBA").resize((24, 24))
        best, score = None, 0.0
        for r, g, b, a in im.getdata():
            if a < 200:
                continue
            h, l, s = colorsys.rgb_to_hls(r / 255, g / 255, b / 255)
            weight = s * (1 - abs(l - 0.5) * 1.6)           # prefer saturated, mid-light pixels over white/grey/black
            if weight > score:
                best, score = (r, g, b), weight
        return "#%02X%02X%02X" % best if best and score > 0.15 else None
    except Exception:
        return None


def _normalise(raw: bytes) -> bytes | None:
    """Any icon format (ico/png/jpg/gif) -> a 64 px PNG, or None if it is not a real image."""
    try:
        from PIL import Image
        im = Image.open(io.BytesIO(raw))
        if getattr(im, "n_frames", 1) > 1 and im.format == "ICO":
            im.size = max(im.info.get("sizes", {(32, 32)}))
            im.load()
        im = im.convert("RGBA")
        im.thumbnail((SIZE, SIZE))
        out = io.BytesIO()
        im.save(out, "PNG")
        return out.getvalue()
    except Exception:
        return None


async def fetch(domain: str) -> bytes | None:
    base = await __import__("asyncio").to_thread(webintel.safe_url, f"https://{domain}")
    async with httpx.AsyncClient(timeout=6, follow_redirects=True, headers={"User-Agent": "Mozilla/5.0 SlipstreamIcon"},
                                 event_hooks=webintel.PUBLIC_ONLY) as c:
        for path in ("/favicon.ico", "/apple-touch-icon.png"):
            try:
                r = await c.get(base.rstrip("/") + path)
            except (httpx.HTTPError, ValueError):
                continue
            if r.status_code == 200 and 100 < len(r.content) <= MAX_BYTES:
                png = _normalise(r.content)
                if png:
                    return png
    return None


async def icon(domain: str) -> tuple[bytes, str]:
    """(bytes, media type) for a site's icon: cached PNG, or fetched once, or a letter tile."""
    domain = domain.lower().strip().removeprefix("www.")
    path = _dir() / f"{domain}.png"
    if path.is_file():
        return path.read_bytes(), "image/png"
    tile = _dir() / f"{domain}.svg"
    if tile.is_file():
        return tile.read_bytes(), "image/svg+xml"
    png = None
    try:
        png = await fetch(domain)
    except ValueError:
        pass
    except Exception as e:
        log.debug("icon fetch failed for %s: %s", domain, e)
    if png:
        path.write_bytes(png)
        color = dominant_color(png)
        if color:
            (_dir() / f"{domain}.color").write_text(color, encoding="utf-8")
        return png, "image/png"
    svg = monogram(domain.split(".")[-2] if "." in domain else domain)
    tile.write_bytes(svg)                                  # remember the failure: don't hit the site again
    return svg, "image/svg+xml"


def cached_color(domain: str) -> str:
    f = _dir() / f"{domain}.color"
    if f.is_file():
        return f.read_text(encoding="utf-8").strip() or hash_color(domain)
    return hash_color(domain)
