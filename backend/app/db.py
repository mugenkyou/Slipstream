"""SQLite persistence: entities, memories, tasks, agent runs, approvals, artifacts and the audit log.

A single connection guarded by a lock is plenty for a single-user agent; all public helpers are
synchronous and fast (<1 ms on the demo store), so they are called directly from async code.
"""

from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
import uuid
from typing import Any, Iterable

from .config import settings
from .postgres import Postgres

_lock = threading.RLock()
_conn: sqlite3.Connection | Postgres | None = None

def using_postgres() -> bool:
    return bool(os.getenv("DATABASE_URL"))

def columns(table: str) -> set[str]:
    c = conn()
    if isinstance(c, Postgres):
        return c.columns(table)
    return {r[1] for r in c.execute(f"PRAGMA table_info({table})")}

SCHEMA = """
CREATE TABLE IF NOT EXISTS app_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS profile (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT 'user',
    updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS entities (
    id TEXT PRIMARY KEY,
    type TEXT NOT NULL,                -- person | organisation | project | place
    canonical_name TEXT NOT NULL,
    aliases TEXT NOT NULL DEFAULT '[]',
    identifiers TEXT NOT NULL DEFAULT '{}',   -- {"phone": "...", "email": "..."}
    relationship TEXT NOT NULL DEFAULT '',
    notes TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL DEFAULT 'user',
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS memories (
    id TEXT PRIMARY KEY,
    category TEXT NOT NULL,            -- profile | entity | episodic | semantic | procedural | context
    content TEXT NOT NULL,
    entity_id TEXT,
    source TEXT NOT NULL,              -- user | sms | call | notification | share | task:<id> | seed
    confidence REAL NOT NULL DEFAULT 1.0,
    status TEXT NOT NULL DEFAULT 'active',   -- active | proposed | rejected
    sensitive INTEGER NOT NULL DEFAULT 0,
    meta TEXT NOT NULL DEFAULT '{}',
    occurred_at REAL,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_memories_status ON memories(status);
CREATE TABLE IF NOT EXISTS tasks (
    id TEXT PRIMARY KEY,
    instruction TEXT NOT NULL,
    language TEXT NOT NULL DEFAULT 'en-IN',
    source TEXT NOT NULL DEFAULT 'text',
    status TEXT NOT NULL,
    plan TEXT,
    result TEXT,
    error TEXT,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS agent_runs (
    id TEXT PRIMARY KEY,
    task_id TEXT NOT NULL,
    step_id TEXT NOT NULL,
    role TEXT NOT NULL,
    title TEXT NOT NULL,
    instruction TEXT NOT NULL,
    depends_on TEXT NOT NULL DEFAULT '[]',
    status TEXT NOT NULL,
    current_operation TEXT NOT NULL DEFAULT '',
    output TEXT,
    error TEXT,
    attempts INTEGER NOT NULL DEFAULT 0,
    created_at REAL NOT NULL,
    started_at REAL,
    finished_at REAL
);
CREATE INDEX IF NOT EXISTS idx_agent_runs_task ON agent_runs(task_id);
CREATE TABLE IF NOT EXISTS approvals (
    id TEXT PRIMARY KEY,
    task_id TEXT NOT NULL,
    agent_id TEXT,
    kind TEXT NOT NULL,                -- approval | clarification
    action_type TEXT NOT NULL,
    risk TEXT NOT NULL,                -- low | medium | high
    title TEXT NOT NULL,
    target TEXT NOT NULL DEFAULT '',
    payload TEXT NOT NULL DEFAULT '{}',
    options TEXT NOT NULL DEFAULT '[]',
    status TEXT NOT NULL,              -- pending | approved | rejected | expired | cancelled
    decision TEXT,
    created_at REAL NOT NULL,
    decided_at REAL
);
CREATE TABLE IF NOT EXISTS artifacts (
    id TEXT PRIMARY KEY,
    task_id TEXT NOT NULL,
    agent_id TEXT,
    kind TEXT NOT NULL,                -- pptx | markdown | screenshot | json
    name TEXT NOT NULL,
    path TEXT NOT NULL,
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS events (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    id TEXT NOT NULL,
    task_id TEXT,
    agent_id TEXT,
    actor TEXT NOT NULL,
    type TEXT NOT NULL,
    data TEXT NOT NULL DEFAULT '{}',
    ts REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_events_task ON events(task_id);
CREATE INDEX IF NOT EXISTS idx_events_ts ON events(ts, seq);
CREATE TABLE IF NOT EXISTS sessions (
    id TEXT PRIMARY KEY,
    started_at REAL NOT NULL,
    last_active REAL NOT NULL,
    devices TEXT NOT NULL DEFAULT '[]',
    title TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS session_turns (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL,
    role TEXT NOT NULL,                -- user | assistant | tool
    device TEXT NOT NULL DEFAULT '',   -- phone | desktop | web
    text TEXT NOT NULL,
    meta TEXT NOT NULL DEFAULT '{}',
    ts REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_turns_session ON session_turns(session_id);
CREATE TABLE IF NOT EXISTS devices (
    id TEXT PRIMARY KEY,               -- phone | desktop (one user, one of each for now)
    kind TEXT NOT NULL,
    name TEXT NOT NULL DEFAULT '',
    info TEXT NOT NULL DEFAULT '{}',
    last_seen REAL NOT NULL DEFAULT 0,
    capabilities TEXT NOT NULL DEFAULT '[]'
);
"""
TASK_MIGRATIONS = [
    ("tasks", "session_id", "TEXT"),
    ("tasks", "origin_device", "TEXT"),
    ("tasks", "target_device", "TEXT"),
    ("events", "session_id", "TEXT"),
]

# Memory v2: bi-temporal facts (valid_from/invalid_at), supersession chains, stable fact keys, due dates, FTS5 recall.
MIGRATIONS = [
    ("memories", "fact_key", "TEXT"),
    ("memories", "valid_from", "REAL"),
    ("memories", "invalid_at", "REAL"),
    ("memories", "superseded_by", "TEXT"),
    ("memories", "due_at", "REAL"),
]
FTS_SQL = """
CREATE VIRTUAL TABLE IF NOT EXISTS memories_fts USING fts5(id UNINDEXED, content, tokenize='unicode61 remove_diacritics 2');
CREATE TRIGGER IF NOT EXISTS mem_ai AFTER INSERT ON memories BEGIN
  INSERT INTO memories_fts(id, content) VALUES (new.id, new.content); END;
CREATE TRIGGER IF NOT EXISTS mem_ad AFTER DELETE ON memories BEGIN
  DELETE FROM memories_fts WHERE id = old.id; END;
CREATE TRIGGER IF NOT EXISTS mem_au AFTER UPDATE OF content ON memories BEGIN
  UPDATE memories_fts SET content = new.content WHERE id = new.id; END;
CREATE INDEX IF NOT EXISTS idx_memories_key ON memories(fact_key);
CREATE INDEX IF NOT EXISTS idx_memories_due ON memories(due_at);
"""

JSON_COLUMNS = {"aliases", "identifiers", "meta", "plan", "result", "depends_on", "output", "payload",
                "options", "decision", "data", "devices", "info", "capabilities"}


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:10]}"


def now() -> float:
    return time.time()


def conn() -> sqlite3.Connection | Postgres:
    global _conn
    with _lock:
        if _conn is None and using_postgres():
            pg = Postgres(os.environ["DATABASE_URL"])
            with pg.connection.transaction():
                pg.executescript(SCHEMA)
                for table, col, typ in MIGRATIONS + TASK_MIGRATIONS:
                    pg.executescript(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {col} {typ}")
                pg.executescript("CREATE INDEX IF NOT EXISTS idx_memories_content ON memories USING gin (to_tsvector('simple', content));"
                                 "CREATE INDEX IF NOT EXISTS idx_memories_key ON memories(fact_key);"
                                 "CREATE INDEX IF NOT EXISTS idx_memories_due ON memories(due_at);")
            _conn = pg
        if _conn is None:
            settings.db_path.parent.mkdir(parents=True, exist_ok=True)
            _conn = sqlite3.connect(settings.db_path, check_same_thread=False)
            _conn.row_factory = sqlite3.Row
            _conn.execute("PRAGMA journal_mode=WAL")
            _conn.executescript(SCHEMA)
            for table, col, typ in MIGRATIONS + TASK_MIGRATIONS:
                cols = {r[1] for r in _conn.execute(f"PRAGMA table_info({table})")}
                if col not in cols:
                    _conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {typ}")
            fresh_fts = not _conn.execute("SELECT 1 FROM sqlite_master WHERE name='memories_fts'").fetchone()
            _conn.executescript(FTS_SQL)
            if fresh_fts:  # backfill the index for existing databases
                _conn.execute("INSERT INTO memories_fts(id, content) SELECT id, content FROM memories")
            _conn.commit()
        return _conn


def _decode(row: sqlite3.Row | None) -> dict | None:
    if row is None:
        return None
    out: dict[str, Any] = {}
    for k in row.keys():
        v = row[k]
        if k in JSON_COLUMNS and isinstance(v, str):
            try:
                v = json.loads(v)
            except json.JSONDecodeError:
                pass
        out[k] = v
    return out


def _encode(values: dict) -> dict:
    return {k: (json.dumps(v, ensure_ascii=False) if k in JSON_COLUMNS and not isinstance(v, str) and v is not None else v)
            for k, v in values.items()}


def insert(table: str, values: dict) -> dict:
    vals = _encode(values)
    cols = ", ".join(vals)
    marks = ", ".join("?" for _ in vals)
    with _lock:
        c = conn()
        c.execute(f"INSERT INTO {table} ({cols}) VALUES ({marks})", list(vals.values()))
        c.commit()
    return values


def update(table: str, key: str, key_value: Any, values: dict) -> None:
    if not values:
        return
    vals = _encode(values)
    sets = ", ".join(f"{k} = ?" for k in vals)
    with _lock:
        c = conn()
        c.execute(f"UPDATE {table} SET {sets} WHERE {key} = ?", [*vals.values(), key_value])
        c.commit()


def delete(table: str, key: str, key_value: Any) -> int:
    with _lock:
        c = conn()
        cur = c.execute(f"DELETE FROM {table} WHERE {key} = ?", [key_value])
        c.commit()
        return cur.rowcount


def get(table: str, key: str, key_value: Any) -> dict | None:
    with _lock:
        row = conn().execute(f"SELECT * FROM {table} WHERE {key} = ?", [key_value]).fetchone()
    return _decode(row)


def query(sql: str, params: Iterable[Any] = ()) -> list[dict]:
    with _lock:
        rows = conn().execute(sql, list(params)).fetchall()
    return [_decode(r) for r in rows]  # type: ignore[misc]


def execute(sql: str, params: Iterable[Any] = ()) -> None:
    with _lock:
        c = conn()
        c.execute(sql, list(params))
        c.commit()


# ---- profile helpers ----------------------------------------------------------

def get_profile() -> dict[str, str]:
    return {r["key"]: r["value"] for r in query("SELECT key, value FROM profile ORDER BY key")}


def set_profile(key: str, value: str, source: str = "user") -> None:
    with _lock:
        c = conn()
        c.execute("INSERT INTO profile (key, value, source, updated_at) VALUES (?, ?, ?, ?) "
                  "ON CONFLICT(key) DO UPDATE SET value = excluded.value, source = excluded.source, "
                  "updated_at = excluded.updated_at", [key, value, source, now()])
        c.commit()
