"""One session, many surfaces: turns from Slipstream bar, the web app, the phone and a voice call all land in the same
conversation, tagged with where they came from, and the web app can read them live."""

import os
import sys
import tempfile
from pathlib import Path

os.environ["DATA_DIR"] = tempfile.mkdtemp(prefix="slipstream_surf_")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402

from app import db  # noqa: E402


def test_turns_from_every_surface_are_one_conversation():
    from app.main import app
    with TestClient(app) as c:
        h = {"Authorization": f"Bearer {os.getenv('APP_TOKEN', '')}"} if os.getenv("APP_TOKEN") else {}
        c.post("/api/v1/tasks", json={"instruction": "what's pending", "source": "voice"},
               headers={**h, "X-Equal-Surface": "slipstream", "X-Equal-Device": "desktop"})
        c.post("/api/v1/tasks", json={"instruction": "remember that my gym is at 6", "source": "text"},
               headers={**h, "X-Equal-Surface": "web", "X-Equal-Device": "desktop"})
        c.post("/api/v1/session/turn", json={"role": "user", "text": "call me later", "device": "phone",
                                              "meta": {"surface": "voice"}}, headers=h)
        r = c.get("/api/v1/session/turns", headers=h).json()
        users = [(t["surface"], t["text"]) for t in r["turns"] if t["role"] == "user"]
        assert ("slipstream", "what's pending") in users
        assert ("web", "remember that my gym is at 6") in users
        assert ("voice", "call me later") in users
        assert len({t["seq"] for t in r["turns"]}) == len(r["turns"])
        assert any(t["role"] == "assistant" for t in r["turns"])      # replies are in the same feed


def test_line_reports_locked_while_a_call_is_live():
    from app import embeddings
    from app.main import app
    with TestClient(app) as c:
        h = {"X-Equal-Token": os.getenv("APP_TOKEN", "")} if os.getenv("APP_TOKEN") else {}
        embeddings.set_live(True)
        try:
            assert c.get("/api/v1/slipstream", headers=h).json()["locked"] is True
        finally:
            embeddings.set_live(False)
        assert c.get("/api/v1/slipstream", headers=h).json()["locked"] is False
