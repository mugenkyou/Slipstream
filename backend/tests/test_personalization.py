"""What the user chose about themselves and the assistant: saved, optional, and really used."""
import asyncio

import pytest
from fastapi.testclient import TestClient

from app import knowledge, main, persona, profile, ui_prefs, voice
from app.config import settings


@pytest.fixture(autouse=True)
def restore():
    before = ui_prefs.get()
    yield
    ui_prefs.save(before)
    profile.save({"pronouns": ""})


def test_everything_can_be_set_edited_and_left_empty():
    c = TestClient(main.app)
    assert c.put("/api/v1/profile", json={"name": "Ada", "pronouns": "she/her"}).json()["pronouns"] == "she/her"
    assert c.put("/api/v1/profile", json={"pronouns": ""}).json()["pronouns"] == ""
    saved = c.put("/api/v1/ui", json={"gender": "nonbinary", "language": "te", "reply_style": "short", "tts_speed": 1.25, "mic_label": "Headset"}).json()
    assert (saved["gender"], saved["language"], saved["reply_style"], saved["tts_speed"], saved["mic_label"]) == ("nonbinary", "te", "short", 1.25, "Headset")
    assert c.put("/api/v1/ui", json={"gender": ""}).json()["gender"] == ""
    for bad in ({"gender": "x"}, {"language": "fr"}, {"reply_style": "rude"}, {"tts_speed": 9}):
        assert c.put("/api/v1/ui", json=bad).status_code == 422


def test_someone_from_before_keeps_their_settings_and_gets_the_defaults():
    import json

    from app import db
    db.execute("INSERT OR REPLACE INTO app_settings (key, value) VALUES (?, ?)", ["ui_prefs", json.dumps({"theme": "dark", "nickname": "Jarvis", "onboarded": True})])
    now = ui_prefs.get()
    assert (now["theme"], now["nickname"], now["onboarded"]) == ("dark", "Jarvis", True)
    assert now["approve_messages"] is True
    assert (now["gender"], now["language"], now["reply_style"], now["stt_fallback"]) == ("", "auto", "balanced", True)


def test_only_a_real_no_turns_approval_off_and_it_stays_off():
    import json

    from app import db, risk

    def stored(values):
        db.execute("INSERT OR REPLACE INTO app_settings (key, value) VALUES (?, ?)", ["ui_prefs", values])
        return risk.ask_before_messages()
    for damaged in ("{", "{}", '{"approve_messages": null}', '{"approve_messages": 0}', '{"approve_messages": ""}'):
        assert stored(damaged) is True, damaged
    assert stored(json.dumps({"approve_messages": False, "theme": "dark"})) is False
    ui_prefs.save({"theme": "light", "onboarded": True})                  # another setting, or setup, does not switch it back
    assert risk.ask_before_messages() is False


def test_pronouns_reach_the_assistant_and_gender_never_does():
    profile.save({"pronouns": "they/them"})
    ui_prefs.save({"gender": "female"})
    said = knowledge.user_model_prompt() + persona.personal()
    assert "they/them" in said and "female" not in said and "gender" not in said


def test_the_choices_reach_the_model_and_the_defaults_add_nothing():
    ui_prefs.save({"nickname": "Pilot", "reply_style": "balanced", "language": "auto"})
    assert persona.personal() == ""
    ui_prefs.save({"nickname": "Jarvis", "reply_style": "short", "language": "hi"})
    from app import agent
    seen = []

    async def chat(messages, tools):
        seen.append(messages[0]["content"])
        raise RuntimeError("enough")
    with pytest.raises(RuntimeError):
        asyncio.run(agent.run("how are you", chat=chat))
    assert "Jarvis" in seen[0] and "as short as possible" in seen[0]
    from app import lang
    assert seen[0].index("preferred language is Hindi") < seen[0].index(lang.prompt("how are you"))        # the lock has the last word


class Reply:
    def __init__(self, status, body):
        self.status_code, self._body, self.text = status, body, str(body)

    def json(self):
        return self._body


@pytest.fixture
def sarvam(monkeypatch):
    monkeypatch.setattr(settings, "voice_provider", "sarvam")
    monkeypatch.setattr(settings, "sarvam_api_key", "k")
    monkeypatch.setattr(settings, "sarvam_tts_model", "bulbul:v4-flash")
    monkeypatch.setattr(settings, "sarvam_tts_speaker", "sanchita_en_companion")

    async def post(path, timeout, json):
        sent.append(dict(json))
        refused = json["speaker"] in sent.refuse
        return Reply(400, {"error": "speaker"}) if refused else Reply(200, {"audios": ["UklGRg=="]})

    class Sent(list):
        refuse = ()
    sent = Sent()
    monkeypatch.setattr(voice, "_sarvam_post", post)
    return sent


def test_the_chosen_voice_and_speed_are_what_is_asked_for(sarvam):
    ui_prefs.save({"tts_voice": "simran_en_customer", "tts_speed": 1.5})
    asyncio.run(voice.speak("Hello", "en-IN"))
    assert (sarvam[0]["speaker"], sarvam[0]["pace"]) == ("simran_en_customer", 1.5)
    ui_prefs.save({"tts_voice": "nova"})                               # another service's voice is not sent
    asyncio.run(voice.speak("Hello", "en-IN"))
    assert sarvam[1]["speaker"] == "sanchita_en_companion"


def test_a_voice_the_service_no_longer_has_does_not_make_it_silent(sarvam):
    sarvam.refuse = ("simran_en_customer",)
    ui_prefs.save({"tts_voice": "simran_en_customer"})
    assert asyncio.run(voice.speak("Hello", "en-IN"))
    assert sarvam[-1]["speaker"] == "sanchita_en_companion"


def test_no_speed_is_offered_where_it_would_do_nothing(monkeypatch):
    monkeypatch.setattr(settings, "voice_provider", "openai")
    monkeypatch.setattr(settings, "openai_api_key", "")
    assert voice.options()["voices"] == []
    monkeypatch.setattr(settings, "openai_api_key", "k")
    monkeypatch.setattr(settings, "openai_tts_model", "gpt-4o-mini-tts")
    assert voice.options()["speed"] is False and "marin" in voice.options()["voices"]
    monkeypatch.setattr(settings, "openai_tts_model", "tts-1")
    assert voice.options()["speed"] is True and "marin" not in voice.options()["voices"]
