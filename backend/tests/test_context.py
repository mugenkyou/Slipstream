"""Context engineering: layered, budgeted context that carries the user model, ranked pending work, and the
cross-device session; endpoints expose it."""

import asyncio
import os
import sys
import tempfile
import time
from pathlib import Path

os.environ["DATA_DIR"] = tempfile.mkdtemp(prefix="slipstream_ctx_")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402

from app import context, db, devices, knowledge, memory, sessions  # noqa: E402


def test_layers_and_budget():
    db.conn()
    knowledge.update_user_model({"communication_style": "short, Telugu-English mix", "priorities": {"family": 5}})
    memory.add_memory("Electricity bill of 2340 due on the 25th", source="user")
    knowledge.add_commitment("Pay electricity bill", importance=4)
    knowledge.add_commitment("Call Amma about Diwali plans", importance=3)
    devices.hello("phone", {"model": "Pixel"})
    for i in range(14):
        sessions.add_turn("user", f"turn number {i} about the electricity bill and plans " * 3, "phone")
    layers = context.build({"id": "", "instruction": "pay my electricity bill", "origin_device": "phone",
                            "session_id": sessions.current_id()}, publish=False)
    assert "Telugu-English" in layers["core"]
    assert "Electricity bill" in layers["memories"]
    assert "Pay electricity bill" in layers["pending"]
    assert "phone: online" in layers["world"]
    assert layers["session"].startswith("Earlier:")           # old turns compressed, recent verbatim
    for k, v in layers.items():
        assert len(v) <= context.BUDGET[k], k
    scoped = context.for_agent("research", layers)
    assert "WHO THE USER IS" in scoped and "DEVICES" not in scoped and "CONVERSATION" not in scoped


def test_endpoints(monkeypatch):
    from app import router
    from app.config import settings
    from app.main import app

    def run_pending(device):
        asyncio.get_running_loop()   # the real dispatcher schedules work on this loop
        return f"Started on {device}"

    monkeypatch.setattr(router, "run_pending", run_pending)
    with TestClient(app) as c:
        h = {"X-Equal-Token": settings.app_token} if settings.app_token else {}
        r = c.post("/api/v1/knowledge/pending", json={"title": "Renew passport", "importance": 5}, headers=h)
        assert r.status_code == 201
        ranked = c.get("/api/v1/knowledge/pending", headers=h).json()["pending"]
        assert ranked[0]["title"] == "Renew passport" and ranked[0]["score"] > ranked[-1]["score"]
        um = c.patch("/api/v1/knowledge/user-model", json={"routines": ["gym 6 AM weekdays"]}, headers=h).json()
        assert "gym 6 AM weekdays" in um["model"]["routines"]
        prev = c.get("/api/v1/context/preview", params={"q": "renew my passport"}, headers=h).json()
        assert "Renew passport" in prev["layers"]["pending"]
        md = c.get("/api/v1/knowledge/export.md", headers=h).text
        assert "Renew passport" in md and "gym 6 AM" in md
        run = c.post("/api/v1/knowledge/run-pending", params={"device": "phone"}, headers=h)
        assert run.status_code == 200
        assert run.json() == {"reply": "Started on phone"}


def test_slipstream_visibility_is_shared_and_only_local(monkeypatch):
    from app import slipstream
    from app.config import settings
    from app.main import app

    monkeypatch.setattr(slipstream, "available", lambda: True)
    headers = {"X-Equal-Token": settings.app_token} if settings.app_token else {}
    local_url = "http://127.0.0.1:8080"
    off = {"cursor_everywhere": False, "companion": False, "keep_island": True}
    with TestClient(app, base_url=local_url, client=("127.0.0.1", 50000)) as local:
        local.post("/api/v1/slipstream/heartbeat", headers=headers)
        hidden = local.put("/api/v1/slipstream", json={"visible": False}, headers={**headers, "Origin": local_url})
        assert hidden.json() == {"available": True, "visible": False, "style": "bar"}
        assert local.post("/api/v1/slipstream/heartbeat", headers=headers).json() == {"visible": False, "style": "bar", "commands": [], **off}
        cross_origin = local.put("/api/v1/slipstream", json={"visible": True}, headers={**headers, "Origin": "http://other.test"})
        assert cross_origin.status_code == 403
        assert local.get("/api/v1/slipstream", headers=headers).json()["visible"] is False
        assert local.put("/api/v1/slipstream", json={"visible": True}, headers=headers).status_code == 200
        assert local.post("/api/v1/slipstream/heartbeat", headers=headers).json() == {"visible": True, "style": "bar", "commands": [], **off}
        assert local.put("/api/v1/slipstream", json={"companion": True}, headers=headers).json()["companion"] is True
        assert local.put("/api/v1/slipstream", json={"install_cursor_scheme": True}, headers=headers).status_code == 200
        beat = local.post("/api/v1/slipstream/heartbeat", headers=headers).json()
        assert beat["companion"] is True and beat["commands"] == [{"cmd": "install_cursor_scheme"}]
        local.put("/api/v1/slipstream", json={"companion": False}, headers=headers)
    with TestClient(app, base_url=local_url, client=("192.0.2.10", 50000)) as remote:
        assert remote.put("/api/v1/slipstream", json={"visible": True}, headers=headers).status_code == 403


def test_voice_reply_is_recalled_after_switching_to_text(monkeypatch):
    from app.config import settings
    from app.main import app
    from app.supervisor import Plan, supervisor

    async def plan(task, snapshot, attachments):
        return Plan(language="en-IN", intent_english=task["instruction"], direct_answer="The handoff is on Thursday.")

    monkeypatch.setattr(supervisor, "_plan", plan)
    headers = {"X-Equal-Device": "desktop", "X-Equal-Token": settings.app_token}
    with TestClient(app) as client:
        first = client.post("/api/v1/tasks", json={"instruction": "What about that?", "source": "voice"},
                            headers=headers).json()
        for _ in range(30):
            detail = client.get(f"/api/v1/tasks/{first['id']}", headers=headers).json()
            if detail["status"] == "COMPLETED":
                break
            time.sleep(0.03)
        assert detail["status"] == "COMPLETED"
        next_turn = client.post("/api/v1/tasks", json={"instruction": "What did you just say?", "source": "text"},
                                headers=headers).json()
    assert next_turn["session_id"] == first["session_id"]
    assert "The handoff is on Thursday" in next_turn["result"]["spoken"]


def test_hosted_slipstream_requires_auth_and_a_connected_desktop(monkeypatch):
    from app import slipstream
    from app.config import settings
    from app.main import app

    monkeypatch.setattr(settings, "slipstream_remote_enabled", True)
    monkeypatch.setattr(settings, "app_token", "a-test-token-for-the-hosted-app")
    monkeypatch.setattr(settings, "public_base_url", "https://slipstream.example.test")
    monkeypatch.setattr(slipstream, "available", lambda: False)
    monkeypatch.setattr(slipstream, "running", lambda: False)
    base = settings.public_base_url
    with TestClient(app, base_url=base, client=("192.0.2.10", 50000)) as remote:
        assert remote.get("/mcp/sse").status_code == 401
        assert remote.post("/api/v1/slipstream/heartbeat").status_code == 401
        headers = {"X-Equal-Token": settings.app_token, "Origin": base}
        assert remote.put("/api/v1/slipstream", json={"visible": True}, headers=headers).status_code == 409
        assert remote.post("/api/v1/slipstream/heartbeat", headers=headers).status_code == 200
        monkeypatch.setattr(slipstream, "running", lambda: True)
        assert remote.put("/api/v1/slipstream", json={"visible": True}, headers=headers).json()["visible"] is True


def test_calendar_endpoint_returns_structured_events():
    from datetime import datetime, timedelta, timezone

    from app import context_ingest
    from app.main import app
    soon = (datetime.now(timezone.utc) + timedelta(days=1)).timestamp() * 1000
    context_ingest.ingest_calendar([{"id": "e1", "title": "Atlas launch review", "start": soon, "end": soon + 3600000,
                                     "location": "Room 4", "attendees": ["Priya"]}])
    with TestClient(app) as c:
        h = {"X-Equal-Token": os.getenv("APP_TOKEN", "")} if os.getenv("APP_TOKEN") else {}
        ev = c.get("/api/v1/calendar?days=7", headers=h).json()["events"]
        hit = next(e for e in ev if e["title"] == "Atlas launch review")
        assert hit["where"] == "Room 4" and hit["who"] == ["Priya"] and hit["end"] > hit["start"]


def test_learned_profile_excludes_factory_defaults():
    from app import knowledge
    db.conn()
    db.execute("DELETE FROM user_model")
    assert knowledge.learned_user_model() == {}                       # a new user: nothing learned
    knowledge.update_user_model({"routines": ["gym 6 AM weekdays"], "priorities": {"family": 5}})
    got = knowledge.learned_user_model()
    assert got == {"routines": ["gym 6 AM weekdays"], "priorities": {"family": 5}}
