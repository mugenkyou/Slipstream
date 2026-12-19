"""Learned shortcuts: skip the model for sentence shapes we've already seen (no hand-written phrase lists, no
embeddings, so it is safe to use in the middle of a live call: a few regex matches, well under a millisecond).

The first time a command needs the model (~1 s round trip to the US) we keep what it decided as a TEMPLATE: the
sentence with the part that varies (the song, the place) replaced by {q}, plus the resolved app/device/play.

  "play despacito on youtube" -> model -> template "play {q} on youtube"
  "play kesariya on youtube"  -> template match -> query "kesariya"          (no model call, ~0.1 ms)
  "youtube lo arijit songs play chey" -> new shape, no match -> model -> learned for next time

It starts empty, lives in your own DB and grows with use. A shortcut only fires when the WHOLE sentence fits the
template, so an unusual request can't be hijacked by a near-match; anything else goes to the model."""

from __future__ import annotations

import json
import re

from . import db

SCHEMA = """CREATE TABLE IF NOT EXISTS intent_shortcuts (
    id TEXT PRIMARY KEY, template TEXT UNIQUE, intent TEXT, slots TEXT, device TEXT, hits INTEGER DEFAULT 0,
    created_at REAL)"""
_cache: dict = {"n": -1, "rows": []}


def _rows() -> list[dict]:
    db.execute(SCHEMA)
    n = db.query("SELECT count(*) n, coalesce(sum(hits),0) h FROM intent_shortcuts")[0]
    key = (n["n"],)
    if _cache["n"] != key:
        _cache["rows"] = [dict(r, rx=_compile(r["template"])) for r in db.query("SELECT * FROM intent_shortcuts")]
        _cache["n"] = key
    return _cache["rows"]


def _compile(template: str):
    return re.compile("^" + re.escape(template).replace(re.escape("{q}"), r"(?P<q>.+?)") + "$")


def template_of(text: str, query: str | None) -> str | None:
    t = text.lower().strip()
    if not query:
        return t
    i = t.find(query.lower())
    return None if i < 0 else t[:i] + "{q}" + t[i + len(query):]


def learn(text: str, intent: str, slots: dict, device: str, confidence: float) -> None:
    """Keep a confident model decision for app commands (the only family with a variable part we can locate)."""
    if confidence < 0.85 or intent != "open_app":
        return
    tpl = template_of(text, slots.get("query"))
    if tpl is None or len(tpl.replace("{q}", "").strip()) < 3:
        return
    db.execute(SCHEMA)
    if db.query("SELECT 1 FROM intent_shortcuts WHERE template = ?", [tpl]):
        return
    db.insert("intent_shortcuts", {"id": db.new_id("isc"), "template": tpl, "intent": intent, "device": device or "",
                                   "slots": json.dumps({k: v for k, v in slots.items() if k != "query"}), "hits": 0,
                                   "created_at": db.now()})


def match(text: str) -> dict | None:
    t = text.lower().strip()
    for r in _rows():
        m = r["rx"].match(t)
        if m:
            slots = json.loads(r["slots"])
            slots["query"] = (m.groupdict().get("q") or "").strip() or None
            db.execute("UPDATE intent_shortcuts SET hits = hits + 1 WHERE id = ?", [r["id"]])
            return {"intent": r["intent"], "slots": slots, "device": r["device"]}
    return None
