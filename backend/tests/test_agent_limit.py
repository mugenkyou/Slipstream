"""At most AGENT_MAX_CONCURRENCY (5) agents work at once; the rest wait for a free slot, and the bar's count follows."""
import asyncio


def test_never_more_than_five_agents_at_once(monkeypatch):
    from app import db, supervisor as sup_mod
    from app.config import settings

    assert settings.max_active_agents == 5
    peak = {"now": 0, "max": 0}
    seen_loads = []

    async def runner(ctx):
        peak["now"] += 1
        peak["max"] = max(peak["max"], peak["now"])
        await asyncio.sleep(0.05)
        peak["now"] -= 1
        return {"summary": "ok"}

    monkeypatch.setitem(sup_mod.REGISTRY, "loadtest", (runner, "test agent", False))
    monkeypatch.setattr(db, "update", lambda *a, **k: None)

    async def main():
        s = sup_mod.Supervisor()
        task = {"id": "task_load", "instruction": "load test"}
        runs = [{"id": f"run_{i}", "role": "loadtest", "title": f"agent {i}", "started_at": None, "task_id": task["id"],
                 "status": "QUEUED", "attempts": 0} for i in range(8)]

        async def watch():
            for _ in range(6):
                await asyncio.sleep(0.01)
                seen_loads.append(s.load())

        out = await asyncio.gather(*(s._run_worker(task, r, {}, {}) for r in runs), watch())
        return s, out[:-1]

    s, results = asyncio.run(main())
    assert all(r["status"] == "COMPLETED" for r in results)
    assert peak["max"] == 5                                   # 8 agents asked, 5 ran together, 3 waited
    assert any(l["active"] == 5 and l["waiting"] == 3 for l in seen_loads)
    assert s.load() == {"active": 0, "max": 5, "waiting": 0, "agents": []}
