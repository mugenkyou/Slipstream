"""Google Calendar without the phone: read the calendar's own private iCal address, live.

Google Calendar -> Settings -> (your calendar) -> Integrate calendar -> "Secret address in iCal format". Put that URL in
`.env` as CALENDAR_ICS_URL. Nothing is copied into memory: events are fetched on demand (cached for a few minutes) and
shown as they are. Read-only. The URL is a secret: it is never logged or returned to a client."""

from __future__ import annotations

import logging
import time
from datetime import date, datetime, timedelta, timezone

import httpx

from .config import settings

log = logging.getLogger("equal.gcal")
IST = timezone(timedelta(hours=5, minutes=30))
CACHE_S = 300
_cache: dict = {"at": 0.0, "text": ""}


def configured() -> bool:
    return settings.calendar_ics_url.startswith("https://")


async def _feed() -> str | None:
    if time.time() - _cache["at"] < CACHE_S and _cache["text"]:
        return _cache["text"]
    try:
        async with httpx.AsyncClient(timeout=15, follow_redirects=True) as c:
            r = await c.get(settings.calendar_ics_url)
        if r.status_code != 200:
            log.warning("calendar feed returned %s", r.status_code)         # never log the URL: it is a secret
            return _cache["text"] or None
        _cache.update(at=time.time(), text=r.text)
        return r.text
    except httpx.HTTPError as e:
        log.warning("calendar feed failed: %s", type(e).__name__)
        return _cache["text"] or None


def _epoch(value) -> float | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return (value if value.tzinfo else value.replace(tzinfo=IST)).timestamp()
    if isinstance(value, date):                                              # an all-day event starts at local midnight
        return datetime(value.year, value.month, value.day, tzinfo=IST).timestamp()
    return None


def parse(text: str, days: int = 14, now: float | None = None) -> list[dict]:
    """Events (recurring ones expanded) from `now - 1 h` to `days` ahead, soonest first."""
    import icalendar
    import recurring_ical_events
    start = datetime.fromtimestamp((now or time.time()) - 3600, IST)
    end = start + timedelta(days=max(1, min(days, 90)))
    cal = icalendar.Calendar.from_ical(text)
    out = []
    for ev in recurring_ical_events.of(cal).between(start, end):
        begin = _epoch(ev.get("DTSTART").dt if ev.get("DTSTART") else None)
        if begin is None:
            continue
        finish = _epoch(ev.get("DTEND").dt) if ev.get("DTEND") else None
        who = ev.get("ATTENDEE")
        who = who if isinstance(who, list) else ([who] if who else [])
        out.append({"id": f"{ev.get('UID', '')}@{int(begin)}", "title": str(ev.get("SUMMARY") or "Busy"), "start": begin,
                    "end": finish, "where": str(ev.get("LOCATION") or ""),
                    "who": [str(a).removeprefix("mailto:") for a in who][:6]})
    return sorted(out, key=lambda e: e["start"])


async def events(days: int = 14) -> list[dict]:
    if not configured():
        return []
    text = await _feed()
    if not text:
        return []
    try:
        return parse(text, days)
    except Exception as e:                                                   # a malformed feed must not break the page
        log.warning("calendar feed could not be read: %s", type(e).__name__)
        return []
