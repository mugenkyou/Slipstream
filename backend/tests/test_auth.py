"""The server is never left open: a token is made once, kept, shared with the desktop side, and required."""
import importlib
import os
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app import authkey, main
from app.config import settings

ROOT = Path(__file__).resolve().parents[2]


def test_the_token_is_made_once_kept_and_not_stored_in_the_clear(tmp_path):
    first = authkey.ensure(tmp_path)
    assert len(first) >= 32 and authkey.ensure(tmp_path) == first == authkey.read(tmp_path)
    if sys.platform == "win32":
        assert first not in (tmp_path / "token").read_text()
    assert authkey.read(tmp_path / "nowhere") == ""


def test_a_damaged_token_file_is_set_aside_and_replaced(tmp_path):
    (tmp_path / "token").write_text("not a token at all")
    if sys.platform == "win32":
        assert authkey.ensure(tmp_path) == authkey.read(tmp_path) != ""
        assert list(tmp_path.glob("token.unreadable-*"))


@pytest.fixture
def secured(monkeypatch, tmp_path):
    monkeypatch.setenv("APP_TOKEN", "")
    monkeypatch.setattr(settings, "app_token", "")
    monkeypatch.setattr(settings, "token_generated", False)
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    main.secure_token()
    assert os.environ["APP_TOKEN"] == settings.app_token == authkey.read(tmp_path) != ""      # the bar inherits it
    return settings.app_token


def test_every_private_route_needs_the_token_even_from_this_pc(secured):
    c = TestClient(main.app, base_url="http://localhost:8080", client=("127.0.0.1", 5000))
    for path in ("/api/v1/profile", "/api/v1/config", "/api/v1/knowledge/export.md", "/api/v1/desktop", "/api/v1/slipstream", "/api/v1/approvals"):
        assert c.get(path).status_code == 401, path
        assert c.get(path, headers={"X-Equal-Token": "wrong"}).status_code == 401, path
    assert c.get("/api/v1/profile", headers={"X-Equal-Token": secured}).status_code == 200
    assert c.get("/health").status_code == 200 and secured not in c.get("/health").text


def test_the_websocket_needs_the_token(secured):
    c = TestClient(main.app, base_url="http://localhost:8080")
    with pytest.raises(WebSocketDisconnect):
        with c.websocket_connect("/api/v1/stream"):
            pass
    with c.websocket_connect(f"/api/v1/stream?token={secured}"):
        pass


def test_public_pages_never_hand_the_token_to_a_stranger(secured):
    c = TestClient(main.app, base_url="http://192.168.1.5:8080")
    for path in ("/", "/pair", "/pair?t=wrong", "/api/v1/pair/qr.svg", "/overlay"):
        assert secured not in c.get(path).text, path
    assert secured not in c.get(f"/pair?t={secured}").text       # an old link connects, but with a token of the device's own


def test_a_generated_token_does_not_let_a_phone_change_keys(secured):
    c = TestClient(main.app, base_url="http://192.168.1.5:8080", client=("192.168.1.9", 5000))
    r = c.put("/api/v1/keys", json={"name": "OPENAI_API_KEY", "value": "", "test": False}, headers={"X-Equal-Token": secured})
    assert r.status_code == 403


def test_the_desktop_app_reads_the_same_token(secured, monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "desktop"))
    service = importlib.import_module("service")
    assert service.saved_token(ROOT, settings.data_dir) == secured


def test_a_restarted_service_still_treats_the_inherited_token_as_its_own(secured, monkeypatch):
    monkeypatch.setattr(settings, "token_generated", False)         # a new process that got APP_TOKEN from its parent
    main.secure_token()
    assert settings.token_generated is True
    monkeypatch.setattr(settings, "app_token", "the-owners-own-token")
    main.secure_token()
    assert settings.token_generated is False
