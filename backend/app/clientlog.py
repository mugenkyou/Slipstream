"""Stage-by-stage trace from the screens (the bar, the web app, the phone): what the mic heard, what was decided and why.

Each screen posts small events ("mic.on", "speech.end", "stt.result", "wake.ignored", "task.done", "tts.end", "js.error"...).
They go to the backend log, to data/client.log (rotating) and to a short in-memory list you can read at GET /api/v1/client-log.
Transcript text is cut to 40 characters; audio is never sent here."""

from __future__ import annotations

import json
import logging
from collections import deque
from logging.handlers import RotatingFileHandler

from .config import settings

log = logging.getLogger("equal.client")
RECENT: deque = deque(maxlen=800)
_ready = False


def _setup() -> None:
    global _ready
    if _ready:
        return
    _ready = True
    try:
        h = RotatingFileHandler(settings.data_dir / "client.log", maxBytes=2_000_000, backupCount=3, encoding="utf-8")
        h.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
        log.addHandler(h)
        log.setLevel(logging.INFO)
    except OSError:
        pass


def record(events: list[dict]) -> int:
    _setup()
    n = 0
    for e in events[:60]:
        if not isinstance(e, dict):
            continue
        stage = str(e.get("stage", ""))[:40]
        surface = str(e.get("surface", "?"))[:12]
        tag = str(e.get("id", ""))[:8]
        detail = {k: (v if isinstance(v, (int, float, bool)) else str(v)[:120]) for k, v in e.items()
                  if k not in ("stage", "surface", "id", "t")}
        line = {"t": str(e.get("t", ""))[:12], "surface": surface, "id": tag, "stage": stage, **detail}
        RECENT.append(line)
        log.info("[%s %s] %-18s %s", surface, tag, stage, json.dumps(detail, ensure_ascii=False)[:300])
        n += 1
    return n


def recent(limit: int = 100, surface: str = "") -> list[dict]:
    rows = [r for r in RECENT if not surface or r["surface"] == surface]
    return rows[-max(1, min(limit, 800)):]
