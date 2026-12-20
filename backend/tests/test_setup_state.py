"""Setup survives damage and upgrades, readiness tells the truth, and checking a provider never leaks a key."""

import asyncio
import os
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

os.environ.setdefault("DATA_DIR", tempfile.mkdtemp(prefix="slipstream_setup_"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import db, desktop_app, instance_lock, keystore, readiness  # noqa: E402
from app.config import settings  # noqa: E402
from app.llm import llm  # noqa: E402


@pytest.fixture
def folder(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    db.conn()
    return tmp_path


def test_saving_never_overwrites_keys_it_could_not_read(folder):
    (folder / "keys.json").write_text("{ half a file", encoding="utf-8")
    assert keystore.store_problem() and keystore._load_file() == {}
    assert any(i["id"] == "saved_keys" and i["state"] == "needs_user_action" for i in readiness.report())
    keystore._save_file({"TAVILY_API_KEY": "tvly-new"})
    kept = list(folder.glob("keys.unreadable-*.json"))
    assert len(kept) == 1 and kept[0].read_text(encoding="utf-8") == "{ half a file"
    assert keystore._load_file() == {"TAVILY_API_KEY": "tvly-new"} and not keystore.store_problem()
    assert not (folder / "keys.json.new").exists()


def test_a_failed_write_leaves_the_old_keys(folder, monkeypatch):
    keystore._save_file({"TAVILY_API_KEY": "tvly-old"})

    def crash(self, target):
        raise OSError("disk full")
    monkeypatch.setattr(Path, "replace", crash)
    with pytest.raises(OSError):
        keystore._save_file({"TAVILY_API_KEY": "tvly-new"})
    assert keystore._load_file() == {"TAVILY_API_KEY": "tvly-old"}


def test_a_damaged_preferences_file_does_not_restart_setup(folder):
    assert desktop_app.onboarded() is False                       # fresh
    keystore._save_file({"TAVILY_API_KEY": "x"})
    assert desktop_app.onboarded() is False                       # half done: setup is offered again
    (folder / "app.json").write_text("not json", encoding="utf-8")
    assert desktop_app.onboarded() is True
    desktop_app.save_prefs(lan=True)
    assert desktop_app.onboarded() is True and (folder / "app.unreadable.json").read_text() == "not json"
    desktop_app.save_prefs(onboarded=False)
    assert desktop_app.onboarded() is False                       # an explicit choice wins


def test_an_upgrade_with_history_skips_setup_and_a_fresh_one_does_not(folder, monkeypatch):
    rows = []
    monkeypatch.setattr(db, "query", lambda *a: rows)
    desktop_app.adopt_existing_install()
    assert desktop_app.onboarded() is False
    rows.append({"1": 1})
    desktop_app.adopt_existing_install()
    assert desktop_app.onboarded() is True


def test_missing_model_does_not_take_local_parts_down(monkeypatch):
    monkeypatch.setattr(llm, "providers", [])
    state = {i["id"]: i for i in readiness.report()}
    assert state["llm"]["state"] == "not_configured" and state["llm"]["action"]
    assert state["memory"]["state"] == "ready" and state["browser"]["state"] == "ready"


class Models:
    def __init__(self, result):
        self.result = result

    async def list(self):
        if isinstance(self.result, Exception):
            raise self.result
        return NS(data=[NS(id=m) for m in self.result])


def fake(result):
    return NS(name="compat", configured=lambda: True, model=lambda role: {"smart": "a", "fast": "b"}[role],
              _get=lambda: NS(models=Models(result)))


def check(monkeypatch, result):
    monkeypatch.setattr(llm, "providers", [fake(result)])
    return asyncio.run(readiness.validate())[0]


def test_validate_reports_key_reach_and_models_without_leaking(monkeypatch):
    out = check(monkeypatch, ["a"])
    assert out["credentials_ok"] and out["models"]["smart"]["listed"] and not out["models"]["fast"]["listed"]
    refused = RuntimeError("Incorrect API key provided: sk-SECRETSECRETSECRET1234")
    refused.status_code = 401
    out = check(monkeypatch, refused)
    assert out["reachable"] and out["credentials_ok"] is False and "SECRET" not in str(out)
    out = check(monkeypatch, ConnectionError("no route"))
    assert out["reachable"] is False and out["credentials_ok"] is None


def test_only_one_backend_owns_a_data_folder(folder):
    first = instance_lock.acquire()
    assert first and instance_lock.acquire() is None
    first.close()
    second = instance_lock.acquire()
    assert second
    second.close()
