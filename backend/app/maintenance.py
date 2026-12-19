"""Database hygiene: keep the audit trail useful and the database small, without ever deleting the user's own data.

What is pruned (all rule-based, nothing guessed from content):
  events           older than 14 days        the audit/trace trail; recent days stay fully replayable
  approvals        answered/expired > 14 d   pending ones are never touched
  system tasks     > 3 days, no approval     the small holder rows that approvals hang off (hidden from Activity)
  vectors          orphaned                  embeddings whose memory/turn no longer exists
  shortcuts        never used, > 30 days     learned command templates that never fired again
What is NEVER pruned here: memories, people, profile, commitments, conversations, tasks the user can see."""

from __future__ import annotations

import asyncio
import logging

from . import db

log = logging.getLogger("equal.maintenance")
DAY = 86400.0
EVERY_S = 6 * 3600


def prune(now: float | None = None) -> dict:
    now = now or db.now()
    out: dict[str, int] = {}

    def run(name: str, sql: str, params: list | None = None) -> None:
        try:
            with db._lock:
                c = db.conn()
                n = c.execute(sql, params or []).rowcount
                c.commit()
            out[name] = max(n, 0)
        except Exception as e:                      # a missing optional table must not stop the rest
            log.debug("prune %s skipped: %s", name, e)

    run("events", "DELETE FROM events WHERE ts < ?", [now - 14 * DAY])
    run("approvals", "DELETE FROM approvals WHERE status != 'pending' AND created_at < ?", [now - 14 * DAY])
    run("system_tasks", "DELETE FROM tasks WHERE source = 'system' AND created_at < ? "
                        "AND id NOT IN (SELECT task_id FROM approvals WHERE task_id IS NOT NULL)", [now - 3 * DAY])
    run("memory_vectors", "DELETE FROM memory_vectors WHERE id NOT IN (SELECT id FROM memories)")
    run("turn_vectors", "DELETE FROM turn_vectors WHERE seq NOT IN (SELECT seq FROM session_turns)")
    run("shortcuts", "DELETE FROM intent_shortcuts WHERE hits = 0 AND created_at < ?", [now - 30 * DAY])
    try:
        if not db.using_postgres():
            with db._lock:
                c = db.conn()
                c.execute("PRAGMA wal_checkpoint(TRUNCATE)")
                c.execute("PRAGMA optimize")
    except Exception:
        pass
    if any(out.values()):
        log.info("database pruned: %s", {k: v for k, v in out.items() if v})
    return out


async def loop() -> None:
    """Prune shortly after startup, then every few hours."""
    await asyncio.sleep(20)
    while True:
        try:
            await asyncio.to_thread(prune)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            log.warning("maintenance failed: %s", e)
        await asyncio.sleep(EVERY_S)
