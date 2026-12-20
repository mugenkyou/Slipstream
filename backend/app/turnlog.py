"""One line per finished request in data/turns.jsonl (and a readable line in data/slipstream.log), so a bad turn can be
traced from what was heard to what was done: heard text, route, every tool with ok/ms and its error, the reply, total time."""
from __future__ import annotations

import json
import logging
import time

log = logging.getLogger("slipstream.turns")


def write(task_id: str | None, final_type: str, data: dict | None) -> None:
    if not task_id:
        return
    try:
        from . import db
        from .config import settings
        t = db.get("tasks", "id", task_id)
        if not t:
            return
        start = float(t.get("created_at") or time.time()) - 0.5
        rows = db.query("SELECT type, data FROM events WHERE ts >= ? AND (task_id = ? OR (task_id IS NULL AND session_id = ?)) "
                        "AND type IN ('mcp.call','mcp.result','tool.call','tool.result','intent.understood') ORDER BY seq",
                        [start, task_id, t.get("session_id")])
        tools, route = [], ""
        for r in rows:
            d = r["data"] if isinstance(r["data"], dict) else {}
            if r["type"] == "intent.understood":
                route = str(d.get("tier") or d.get("route") or "")
            elif r["type"] in ("mcp.call", "tool.call"):
                tools.append({"tool": d.get("tool") or d.get("name"), "args": {k: str(v)[:80] for k, v in (d.get("args") or {}).items()}})
            elif r["type"] in ("mcp.result", "tool.result"):
                for x in tools:
                    if x["tool"] == (d.get("tool") or d.get("name")) and "ok" not in x:
                        x["ok"], x["ms"] = d.get("ok"), d.get("ms")
                        if not d.get("ok"):
                            x["error"] = str(d.get("result") or d.get("error") or "")[:200]
                        break
        data = data or {}
        line = {"at": time.strftime("%Y-%m-%d %H:%M:%S"), "task": task_id, "status": data.get("outcome") or final_type.split(".")[-1],
                "source": t.get("source"), "heard": (t.get("instruction") or "")[:300], "route": route or t.get("source"),
                "tools": tools, "reply": str(data.get("spoken") or data.get("summary") or "")[:300],
                "error": str(data.get("error") or t.get("error") or "")[:300],
                "ms": round((time.time() - float(t.get("created_at") or time.time())) * 1000)}
        from .redact import redact
        line = redact(line)
        settings.data_dir.mkdir(parents=True, exist_ok=True)
        with open(settings.data_dir / "turns.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps(line, ensure_ascii=False) + "\n")
        failed = [x for x in tools if x.get("ok") is False]
        (log.warning if failed or line["error"] or line["status"] != "completed" else log.info)(
            "TURN %s %s ms=%d heard=%r tools=%s reply=%r%s", line["status"], line["source"], line["ms"], line["heard"][:90],
            ",".join(f"{x['tool']}:{'ok' if x.get('ok') else ('FAIL' if x.get('ok') is False else '?')}" for x in tools) or "-",
            line["reply"][:90], f" error={line['error'][:120]!r}" if line["error"] else "")
    except Exception:
        log.exception("turn log failed")
