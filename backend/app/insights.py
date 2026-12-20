"""Read-only totals for the Insights page, from what Slipstream already records. Nothing is estimated: token counts and
costs are not recorded, so they are not reported."""

from __future__ import annotations

import json
from collections import defaultdict
from datetime import date, datetime, timedelta

from . import db

FAILED = ("FAILED", "PARTIAL", "PARTIALLY_COMPLETED")


def _day(ts: float) -> str:
    return datetime.fromtimestamp(ts).date().isoformat()


def _avg(values: list) -> int | None:
    return round(sum(values) / len(values)) if values else None


def _stats(rows: dict) -> list[dict]:
    out = [{"name": name, "runs": r["runs"], "failed": r["failed"], "avg_ms": _avg(r["ms"])} for name, r in rows.items()]
    return sorted(out, key=lambda r: -r["runs"])


def build(days: int = 30) -> dict:
    days = max(1, min(int(days), 90))
    first = date.today() - timedelta(days=days - 1)
    since = datetime.combine(first, datetime.min.time()).timestamp()

    daily = {(first + timedelta(days=i)).isoformat(): {"completed": 0, "failed": 0, "other": 0} for i in range(days)}
    totals = {"total": 0, "completed": 0, "failed": 0, "other": 0}
    durations = []
    # A "quick" task is written already finished, so its two timestamps are equal: its real time is the request's own timing.
    timed = {}
    for e in db.query("SELECT task_id, data FROM events WHERE ts >= ? AND type = 'turn.timing'", [since]):
        data = e["data"] if isinstance(e["data"], dict) else json.loads(e["data"])
        timed[e["task_id"]] = data.get("ms")
    for t in db.query("SELECT id, status, source, created_at, updated_at FROM tasks WHERE created_at >= ?", [since]):
        if t["source"] == "system":
            continue
        kind = "completed" if t["status"] == "COMPLETED" else "failed" if t["status"] in FAILED else "other"
        totals["total"] += 1
        totals[kind] += 1
        if _day(t["created_at"]) in daily:
            daily[_day(t["created_at"])][kind] += 1
        if kind == "completed":
            ms = timed.get(t["id"]) if t["source"] == "quick" else (t["updated_at"] - t["created_at"]) * 1000
            if ms is not None:
                durations.append(ms)

    blank = lambda: {"runs": 0, "failed": 0, "ms": []}
    agents, tools, models = defaultdict(blank), defaultdict(blank), defaultdict(blank)

    def count(table: dict, name: str, ok: bool, ms) -> None:
        row = table[name]
        row["runs"] += 1
        row["failed"] += 0 if ok else 1
        if isinstance(ms, (int, float)):
            row["ms"].append(ms)

    for a in db.query("SELECT role, status, started_at, finished_at FROM agent_runs WHERE created_at >= ?", [since]):
        ms = (a["finished_at"] - a["started_at"]) * 1000 if a["started_at"] and a["finished_at"] else None
        count(agents, a["role"], a["status"] != "FAILED", ms)
    for e in db.query("SELECT type, data FROM events WHERE ts >= ? AND type IN ('mcp.result', 'tool.call', 'agent.model')", [since]):
        try:
            d = e["data"] if isinstance(e["data"], dict) else json.loads(e["data"])
        except ValueError:
            continue
        if e["type"] == "agent.model":
            count(models, d.get("provider") or "unknown", True, d.get("ms"))
        elif d.get("tool"):
            ok = d.get("ok", True) if e["type"] == "mcp.result" else d.get("status") not in ("failed", "error")
            count(tools, d["tool"], bool(ok), d.get("ms", d.get("duration_ms")))

    finished = totals["completed"] + totals["failed"]
    return {"days": days, "totals": totals, "success_rate": totals["completed"] / finished if finished else None,
            "avg_ms": _avg(durations), "daily": [{"date": k, **v} for k, v in daily.items()],
            "tools": _stats(tools)[:10], "agents": _stats(agents), "providers": _stats(models)}
