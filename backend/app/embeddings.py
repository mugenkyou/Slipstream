"""Local multilingual embeddings for memory recall (no API, no GPU).

Model: sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2 via fastembed (ONNX, ~220 MB, 50+ languages
incl. Hindi; Telugu works through transliteration to Latin which we already do). Loaded in a background thread at
startup; until it is ready, recall is pure FTS5 BM25 (so tests/evals are deterministic and startup is instant).

Vectors live in SQLite (`memory_vectors`, float32 blobs). For one user (thousands of facts) a numpy dot product is
sub-millisecond; at multi-user scale this table moves to pgvector."""

from __future__ import annotations

import logging
import os
import threading

import numpy as np

from . import db

log = logging.getLogger("equal.embed")
MODEL = os.getenv("EMBED_MODEL", "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2")
_state: dict = {"model": None, "loading": False, "error": None}

SCHEMA = """CREATE TABLE IF NOT EXISTS memory_vectors (id TEXT PRIMARY KEY, model TEXT, vec BLOB)"""


def _ensure_schema() -> None:
    db.execute(SCHEMA)


_live = {"until": 0.0}
LIVE_TTL_S = 900          # a call that stops sending heartbeats is treated as over after 15 minutes


def set_live(on: bool) -> None:
    """The voice agent tells us a call started/ended. While live, NOTHING embeds: all vector work waits for the
    call to end, so it can never add latency or CPU contention to the conversation."""
    import time
    _live["until"] = time.time() + LIVE_TTL_S if on else 0.0


def live() -> bool:
    import time
    return time.time() < _live["until"]


def ready() -> bool:
    """Usable right now: model loaded AND no call in progress."""
    return _state["model"] is not None and not live()


def load_async() -> None:
    if _state["loading"] or ready() or os.getenv("EMBEDDINGS", "1") == "0":
        return
    _state["loading"] = True

    def _load():
        try:
            from fastembed import TextEmbedding
            _state["model"] = TextEmbedding(MODEL)
            log.info("embeddings ready: %s", MODEL)
            backfill()
        except Exception as e:   # no model = BM25 only, never a crash
            _state["error"] = str(e)
            log.warning("embeddings unavailable (%s); recall stays BM25-only", e)
        finally:
            _state["loading"] = False
    threading.Thread(target=_load, daemon=True, name="embed-load").start()


def embed(texts: list[str]) -> np.ndarray | None:
    m = _state["model"]
    if m is None or not texts or live():
        return None
    from .names import to_latin
    vecs = np.array(list(m.embed([f"{t} {to_latin(t)}" if to_latin(t) != t else t for t in texts])), dtype=np.float32)
    vecs /= np.linalg.norm(vecs, axis=1, keepdims=True) + 1e-9
    return vecs


def index(mem_id: str, text: str) -> None:
    v = embed([text])
    if v is None:
        return
    _ensure_schema()
    db.execute("INSERT OR REPLACE INTO memory_vectors (id, model, vec) VALUES (?, ?, ?)", [mem_id, MODEL, v[0].tobytes()])


def backfill(batch: int = 64) -> int:
    """Embed every active fact that has no vector yet."""
    _ensure_schema()
    rows = db.query("SELECT m.id, m.content FROM memories m LEFT JOIN memory_vectors v ON v.id = m.id "
                    "WHERE v.id IS NULL AND m.status = 'active'")
    for i in range(0, len(rows), batch):
        chunk = rows[i:i + batch]
        vecs = embed([r["content"] for r in chunk])
        if vecs is None:
            return 0
        with db._lock:
            c = db.conn()
            c.executemany("INSERT OR REPLACE INTO memory_vectors (id, model, vec) VALUES (?, ?, ?)",
                          [(r["id"], MODEL, v.tobytes()) for r, v in zip(chunk, vecs)])
            c.commit()
    return len(rows)


def nearest(query: str, k: int = 30) -> list[tuple[str, float]]:
    """[(memory_id, cosine)] for current active facts, best first. Empty if the model isn't ready."""
    q = embed([query])
    if q is None:
        return []
    _ensure_schema()
    rows = db.query("SELECT v.id, v.vec FROM memory_vectors v JOIN memories m ON m.id = v.id "
                    "WHERE m.status = 'active' AND m.invalid_at IS NULL AND v.model = ?", [MODEL])
    if not rows:
        return []
    mat = np.frombuffer(b"".join(r["vec"] for r in rows), dtype=np.float32).reshape(len(rows), -1)
    sims = mat @ q[0]
    order = np.argsort(-sims)[:k]
    return [(rows[i]["id"], float(sims[i])) for i in order]
