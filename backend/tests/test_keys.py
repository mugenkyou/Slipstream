import asyncio

import httpx
import pytest

from app import keystore, redact
from app.config import settings
from app.llm import llm


def test_listing_never_returns_a_secret():
    settings.openai_api_key = "sk-test-1234567890abcdef"
    row = next(k for k in keystore.listing() if k["name"] == "OPENAI_API_KEY")
    assert row["set"] and row["shown"].endswith("cdef") and "sk-test" not in row["shown"]
    settings.openai_api_key = ""


def test_saved_key_is_applied_without_restart_and_removed(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(settings, "openai_api_key", "")
    keystore._rebuild()
    assert "openai" not in llm.active()

    async def accept(name, value):
        return {"ok": True, "tested": True, "message": "accepted"}
    monkeypatch.setattr(keystore, "check", accept)
    out = asyncio.run(keystore.set_key("OPENAI_API_KEY", "sk-live-abcdefghij"))
    assert out["ok"] and settings.openai_api_key == "sk-live-abcdefghij" and "openai" in llm.active()
    assert (tmp_path / "keys.json").exists()
    keystore.clear_key("OPENAI_API_KEY")
    assert settings.openai_api_key == "" and "openai" not in llm.active()


def test_a_refused_key_is_not_stored(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(settings, "tavily_api_key", "")

    async def refuse(name, value):
        return {"ok": False, "tested": True, "message": "Tavily refused this key."}
    monkeypatch.setattr(keystore, "check", refuse)
    out = asyncio.run(keystore.set_key("TAVILY_API_KEY", "bad"))
    assert not out["ok"] and settings.tavily_api_key == "" and not (tmp_path / "keys.json").exists()


def test_custom_model_server_becomes_the_compat_provider(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(settings, "compat_base_url", "")
    monkeypatch.setattr(settings, "compat_api_key", "")
    monkeypatch.setattr(settings, "llm_providers", ["openai"])

    async def accept(c):
        return {"ok": True, "tested": True, "message": "accepted"}
    monkeypatch.setattr(keystore, "check_custom", accept)
    out = asyncio.run(keystore.set_custom("My Qwen", "llm", "sekret-key-9999", "http://localhost:8000/v1", "Qwen/Qwen2.5-7B-Instruct"))
    assert out["ok"] and settings.compat_base_url == "http://localhost:8000/v1" and "compat" in settings.llm_providers
    assert "compat" in llm.active()
    assert keystore.custom_listing()[0]["id"] == "my_qwen" and "sekret" not in str(keystore.custom_listing())
    keystore.clear_custom("my_qwen")
    assert settings.compat_base_url == ""


def test_other_custom_type_is_stored_by_name(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    out = asyncio.run(keystore.set_custom("Weather Co", "other", "abc123"))
    assert out["ok"] and settings.custom_keys["weather_co"] == "abc123"
    keystore.clear_custom("weather_co")
    assert "weather_co" not in settings.custom_keys


@pytest.mark.parametrize("key", ["AQ." + "x" * 40, "AIza" + "x" * 35])
def test_a_gemini_key_under_another_service_is_caught_before_it_is_sent(monkeypatch, key):
    async def never(*a, **k):
        raise AssertionError("the key was sent to the wrong company")
    monkeypatch.setattr(keystore, "_get", never)
    router = next(p["preset"] for p in keystore.PROVIDERS if p["id"] == "openrouter")
    for out in (asyncio.run(keystore.check("OPENAI_API_KEY", key)),
                asyncio.run(keystore.check_custom({"kind": "llm", "label": "OpenRouter", "key": key, "base_url": router["base_url"]}))):
        assert not out["ok"] and "Google Gemini" in out["message"]
    assert key not in redact.redact(f"using {key} now")


@pytest.mark.parametrize("status,ok", [(200, True), (400, False)])
def test_gemini_can_be_chosen_and_a_bad_key_is_called_a_bad_key(monkeypatch, status, ok):
    preset = next(p["preset"] for p in keystore.PROVIDERS if p["id"] == "gemini")

    async def get(url, headers):
        assert url == "https://generativelanguage.googleapis.com/v1beta/openai/models" and headers["Authorization"] == "Bearer AQ.k"
        return httpx.Response(status)
    monkeypatch.setattr(keystore, "_get", get)
    out = asyncio.run(keystore.check_custom({"kind": "llm", "label": "Google Gemini", "key": "AQ.k", "base_url": preset["base_url"]}))
    assert out["ok"] is ok and (ok or "refused this key" in out["message"])
