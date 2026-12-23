"""Permission states come from Windows, never from what somebody clicked."""
import sys

import pytest
from fastapi.testclient import TestClient

from app import main, permissions


@pytest.mark.parametrize("found,state", [
    ({}, "unknown"), ({"HKEY_CURRENT_USER": "Allow", "HKEY_LOCAL_MACHINE": "Allow"}, "allowed"),
    ({"HKEY_CURRENT_USER": "Allow", "HKEY_LOCAL_MACHINE": "Deny"}, "blocked")])
def test_the_microphone_is_blocked_when_any_windows_switch_is_off(monkeypatch, found, state):
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(permissions, "_value", lambda root, key, name: found.get(root))
    assert permissions.microphone() == state


def test_elsewhere_nothing_is_claimed(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    assert permissions.microphone() == permissions.notifications() == "unknown"


def test_every_row_is_complete_and_only_this_computer_may_ask():
    assert {r["id"] for r in permissions.report()} == {"microphone", "notifications", "screen", "control", "phone"}
    assert all(r["state"] and r["why"] for r in permissions.report())
    away = TestClient(main.app, base_url="http://192.168.1.9:8080", client=("192.168.1.20", 5000))
    assert away.get("/api/v1/desktop/permissions").status_code in (401, 403)
    assert away.post("/api/v1/desktop/permissions/microphone/open").status_code in (401, 403)


def test_only_the_two_windows_pages_can_be_opened(monkeypatch):
    opened = []
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(permissions.os, "startfile", opened.append, raising=False)
    c = TestClient(main.app, base_url="http://127.0.0.1:8080", client=("127.0.0.1", 5000))
    assert c.post("/api/v1/desktop/permissions/calc.exe/open").status_code == 404
    assert c.post("/api/v1/desktop/permissions/microphone/open").status_code == 200
    assert opened == ["ms-settings:privacy-microphone"]
