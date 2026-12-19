"""Optional Mem0 search index. Facts and their validity still come from SQLite."""

import asyncio
import logging

import httpx

from . import db
from .config import settings

log = logging.getLogger("equal.mem0")
KEY_PREFIX = "mem0:"


def configured() -> bool:
    return bool(settings.mem0_url and settings.mem0_token)


def _client() -> httpx.AsyncClient:
    return httpx.AsyncClient(base_url=settings.mem0_url, headers={"X-Mem0-Token": settings.mem0_token}, timeout=8)


async def sync() -> None:
    async with _client() as client:
        while True:
            try:
                stale = db.query(
                    "SELECT s.key FROM app_settings s LEFT JOIN memories m ON s.key = 'mem0:' || m.id "
                    "AND m.status = 'active' AND m.invalid_at IS NULL AND m.sensitive = 0 AND m.source = 'user' "
                    "WHERE s.key LIKE 'mem0:%' AND m.id IS NULL LIMIT 20"
                )
                for item in stale:
                    (await client.delete(f"/facts/{item['key'][len(KEY_PREFIX):]}")).raise_for_status()
                    db.delete("app_settings", "key", item["key"])
                fresh = db.query(
                    "SELECT m.id, m.content FROM memories m LEFT JOIN app_settings s ON s.key = 'mem0:' || m.id "
                    "WHERE m.status = 'active' AND m.invalid_at IS NULL AND m.sensitive = 0 AND m.source = 'user' "
                    "AND s.key IS NULL ORDER BY m.created_at LIMIT 20"
                )
                for item in fresh:
                    response = await client.put(f"/facts/{item['id']}", json={"text": item["content"][:4000]})
                    response.raise_for_status()
                    db.execute("INSERT OR IGNORE INTO app_settings (key, value) VALUES (?, '1')",
                               [KEY_PREFIX + item["id"]])
            except httpx.HTTPError as exc:
                log.warning("Mem0 sync unavailable: %s", type(exc).__name__)
            await asyncio.sleep(10)


async def recall(query: str) -> list[dict]:
    if not configured():
        return []
    try:
        async with _client() as client:
            response = await client.post("/search", json={"text": query[:2000]})
            response.raise_for_status()
            ids = response.json()["ids"]
    except (httpx.HTTPError, ValueError, KeyError):
        return []
    values = []
    for item_id in ids[:6]:
        row = db.get("memories", "id", item_id)
        if row and row["status"] == "active" and row["invalid_at"] is None and not row["sensitive"] and row["source"] == "user":
            values.append(row)
    return values
