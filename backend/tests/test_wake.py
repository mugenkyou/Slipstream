"""The wake phrase: the nickname rules, what counts as being called, and that an idle microphone stays on this computer."""
import asyncio
import io
import sys
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app import main, ui_prefs, voice, wake, wake_ear


@pytest.mark.parametrize("heard,command", [
    ("Hey Pilot, open Chrome.", "open Chrome."), ("hey pilot open Chrome", "open Chrome"), ("Hey, Pilot! Open Chrome", "Open Chrome"),
    ("Um, hey Pilot, what's the time?", "what's the time?"), ("Hey Pylot, open Chrome", "open Chrome"), ("HeyPilot, stop", "stop"),
    ("Pilot, open Chrome", "open Chrome"), ("Pilot open Chrome", "open Chrome"), ("Pilot.", ""), ("pilot. // //", ""), ("Okay Pilot, stop", "stop"),
    ("Slipstream, open Maps", "open Maps"), ("Hey Slipstream, open Maps", "open Maps"), ("Slip stream open Maps", "open Maps"),
    ("Pilot, is it raining?", "is it raining?"), ("Hey pie lot open Chrome", "open Chrome"), ("Hay Pilot open Chrome", "open Chrome"), ("Hey Pilot.", ""), ("Hey Pilot", "")])
def test_the_phrase_at_the_start_is_heard(heard, command):
    assert wake.after_wake(heard) == command


@pytest.mark.parametrize("heard", [
    "Pilot is a good name", "I spoke to Pilot yesterday", "Pilot was late", "Pilot's here", "The slipstream is fast", "Hey, the pilot is here", "A pilot flew home",
    "Hey. Pilot is a good name.", "Hey everyone, open Chrome", "They pilot the plane", "I said hey Pilot to him", "Hey Pivot, open Chrome",
    "Hey pal, open the door", "Hey Paul", "Hey plot twist", "Hey pilates class is at five", "open Chrome", "Hey", "",
    "..."])
def test_everything_else_is_ordinary_talk(heard):
    assert wake.after_wake(heard) is None


def test_a_configured_name_replaces_the_default():
    assert wake.after_wake("Hey Jarvis, open Chrome", "Jarvis") == "open Chrome"
    assert wake.after_wake("Hey Pilot, open Chrome", "Jarvis") is None and wake.after_wake("Pilot, open Chrome", "Jarvis") is None
    assert wake.after_wake("Slipstream, open Chrome", "Jarvis") == "open Chrome"
    assert wake.after_wake("Slipstream, open Chrome", "Jarvis", slipstream=False) is None
    assert wake.after_wake("Hey slip stream open Chrome", "Slipstream") == "open Chrome"
    assert wake.after_wake("Hey Blue Bird, open Chrome", "Blue Bird") == "open Chrome"


@pytest.mark.parametrize("heard,name", [("Hey Raw You, Open YouTube.", "Raju"), ("Hey Pilots! Open YouTube.", "Pilot"), ("Hey Slips Dream open YouTube", "Slipstream"),
                                        ("Hi Bro, open YouTube", "bro"), ("Hello pilot open YouTube", "pilot")])
def test_after_a_greeting_a_name_that_sounds_the_same_is_enough(heard, name):
    """What Whisper and Moonshine really wrote for these names."""
    assert wake.after_wake(heard, name).lower().startswith("open youtube")


@pytest.mark.parametrize("heard,name", [("Hey, are you coming home?", "Raju"), ("Hey, pull it up", "Pilot"), ("Hey brother, what is up?", "bro"), ("Raw you, open", "Raju"),
                                        ("Hey Rob, open YouTube", "bro"), ("Hey, how are you?", "Nova")])
def test_and_other_words_after_a_greeting_are_not(heard, name):
    assert wake.after_wake(heard, name) is None


def test_a_spelling_the_user_taught_wakes_it_until_the_name_changes(monkeypatch, client):
    client.put("/api/v1/ui", json={"nickname": "Nova"})
    hears(monkeypatch, "Hey Canova.")
    out = post(client, "name", "web")
    assert (out["known"], out["spelling"]) == (False, "canova")
    client.put("/api/v1/ui", json={"wake_heard": "canova|hebrew"})
    assert post(client, "name", "web")["known"] is True
    for said in ("Hey Canova, open Maps", "Canova, open Maps", "Hebrew, open Maps"):
        assert wake.after_wake(said, **ui_prefs.called()) == "open Maps"
    assert wake.after_wake("I met Canova", **ui_prefs.called()) is None
    client.put("/api/v1/ui", json={"nickname": "Raju"})
    assert ui_prefs.get()["wake_heard"] == ""
    assert client.put("/api/v1/ui", json={"wake_heard": "stop"}).status_code == 422


def test_the_greeting_can_be_changed():
    assert wake.after_wake("Yo Pilot, open Chrome", greeting="Yo") == wake.after_wake("Pilot, open Chrome", greeting="Yo") == "open Chrome"
    assert wake.after_wake("Hey Pilot, open Chrome", greeting="Yo") is None and wake.after_wake("Yo Pilot, open Chrome") is None
    assert wake.after_wake("Okay Pilot open Chrome", greeting="Okay") == "open Chrome"
    for bad in ("", "two words", "stop", "h3y", None):
        with pytest.raises(ValueError):
            wake.valid_greeting(bad)


def test_a_typed_message_about_a_pilot_keeps_its_words():
    from app import chain
    from app.textutil import strip_address
    assert strip_address("pilot training near me") == chain.strip_wake("pilot training near me") == "pilot training near me"
    assert strip_address("Pilot, open YouTube") == "open YouTube"


@pytest.mark.parametrize("bad", [None, 5, "", "   ", "Al", "x" * 21, "R2D2", "Pilot!", "one two three", "brrr", "aaa", "xkcdq",
                                 "Hey", "Stop", "<b>", "पायलट"])
def test_a_bad_nickname_is_refused(bad):
    with pytest.raises(ValueError):
        wake.valid_nickname(bad)


def test_the_command_comes_from_the_better_transcript_when_it_can():
    assert wake.command_from("Hey Pilot, open Chrome", "hey pilot open crow", "Pilot") == "open Chrome"
    assert wake.command_from("हे पायलट, क्रोम खोलो", "hey pilot chrome kolo", "Pilot") == "क्रोम खोलो"
    assert wake.command_from("पायलट, क्रोम खोलो", "Pilot chrome kolo", "Pilot") == "क्रोम खोलो"
    assert wake.command_from("Play it open Chrome", "Hey Pilot, open Chrome", "Pilot") == "open Chrome"


@pytest.fixture
def client(monkeypatch):
    before = {k: ui_prefs.get()[k] for k in ("nickname", "stt_engine", "greeting", "wake_slipstream", "language", "wake_heard")}
    ui_prefs.save({"stt_engine": ui_prefs.DEFAULTS["stt_engine"]})               # not what another file left behind
    monkeypatch.setattr(main.settings, "app_token", "t", raising=False)
    c = TestClient(main.app, headers={"X-Equal-Token": "t"})
    yield c
    ui_prefs.save(before)


@pytest.fixture
def cloud(monkeypatch):
    """Records what would have gone to the hosted speech service."""
    sent = []

    async def transcribe(data, *a, **k):
        sent.append(data)
        return {"text": cloud_says[0], "language_code": "en-IN", "model": "fake"}
    cloud_says = ["Hey Pilot, open Chrome"]
    monkeypatch.setattr(voice, "transcribe", transcribe)
    monkeypatch.setattr(voice, "configured", lambda: True)
    sent.append(cloud_says)
    return sent


def hears(monkeypatch, text):
    async def hear(wav, name, engine, timeout=0, fallback=True):
        if isinstance(text, Exception):
            raise text
        return wake_ear.Heard(*text, engine, "fake") if isinstance(text, tuple) else wake_ear.Heard(text, "", engine, "fake")
    monkeypatch.setattr(wake_ear.ear, "hear", hear)


def post(client, listening, surface="", **data):
    r = client.post("/api/v1/voice/transcribe", files={"audio": ("s.wav", io.BytesIO(b"RIFFx"), "audio/wav")}, data={"listening": listening, **data},
                    headers={"X-Equal-Surface": surface, "X-Equal-Mic": "3"})
    assert r.status_code == 200, r.text
    return r.json()


@pytest.mark.parametrize("heard,wake_state,text", [
    ("I spoke to Pilot yesterday", "ignored", ""), ("", "ignored", ""), ("Hey Pilot.", "listen", ""), ("Hey Pilot, stop", "stop", "stop"),
    ("Stop!", "stop", "stop"), (wake_ear.Unavailable("no add-on"), "unavailable", "")])
def test_an_idle_microphone_sends_nothing_to_the_cloud(monkeypatch, client, cloud, heard, wake_state, text):
    hears(monkeypatch, heard)
    out = post(client, "idle")
    assert out["wake"] == wake_state and out["text"] == text and len(cloud) == 1
    if wake_state == "stop":
        assert out["addressed"] is heard.startswith("Hey")              # the client ignores a bare "stop" when nothing is running


def test_only_a_clip_with_the_phrase_is_sent_and_the_phrase_is_removed(monkeypatch, client, cloud):
    hears(monkeypatch, "Hey Pilot, open Crome")
    out = post(client, "idle")
    assert (out["wake"], out["text"], len(cloud)) == ("command", "open Chrome", 2)


def test_in_the_window_and_for_push_to_talk_no_phrase_is_needed(monkeypatch, client, cloud):
    hears(monkeypatch, AssertionError("not asked"))
    cloud[0][0] = "open Chrome"
    assert post(client, "open")["text"] == "open Chrome" and post(client, "")["text"] == "open Chrome"


def test_a_hosted_transcript_in_another_script_is_never_replaced_by_the_english_guess():
    assert wake.command_from("హే పైలట్, క్రోమ్ ఓపెన్ చెయ్యి", "hey pilot chrome open chain", "Pilot") == "క్రోమ్ ఓపెన్ చెయ్యి"
    assert "క్రోమ్" in wake.command_from("హాయ్ పైలెట్ క్రోమ్ తెరువు", "hey pilot come there", "Pilot")


def test_with_no_speech_service_the_window_still_works(monkeypatch, client, cloud):
    monkeypatch.setattr(voice, "configured", lambda: False)
    monkeypatch.setattr(wake_ear, "installed", lambda: True)
    hears(monkeypatch, "open Chrome")
    assert post(client, "open")["text"] == "open Chrome" and len(cloud) == 1
    hears(monkeypatch, "Stop.")
    assert post(client, "open")["wake"] == "stop"


@pytest.fixture
def add_on(monkeypatch):
    monkeypatch.setattr(wake_ear, "installed", lambda: True)


@pytest.mark.parametrize("surface", ["slipstream", "web"])
def test_on_this_pc_the_words_come_from_the_local_engine(monkeypatch, client, cloud, add_on, surface):
    for listening, said in (("idle", "Hey Pilot, open Maps"), ("open", "open Maps"), ("", "open Maps")):
        hears(monkeypatch, said)
        out = post(client, listening, surface)
        assert (out["text"], out["raw_text"], out["model"]) == ("open Maps", said, "whisper fake")
    assert len(cloud) == 1                                                     # nothing was sent


def test_the_engine_is_the_one_chosen_in_settings(monkeypatch, client, cloud, add_on):
    assert client.get("/api/v1/voice/wake").json()["engine"] == "whisper"
    hears(monkeypatch, "open Maps")
    client.put("/api/v1/ui", json={"stt_engine": "moonshine"})
    assert post(client, "", "web")["model"] == "moonshine fake"
    client.put("/api/v1/ui", json={"stt_engine": "cloud"})
    assert post(client, "", "web")["text"] == "Hey Pilot, open Chrome" and len(cloud) == 2
    assert client.put("/api/v1/ui", json={"stt_engine": "siri"}).status_code == 422


def test_the_phone_and_other_languages_keep_the_speech_service(monkeypatch, client, cloud, add_on):
    hears(monkeypatch, AssertionError("not asked"))
    post(client, "", "phone")
    post(client, "", "web", language="te-IN")
    assert len(cloud) == 3


@pytest.mark.parametrize("listening,said", [
    ("idle", "Hey Pilot, delete delete delete"), ("open", "delete delete delete"), ("", "delete delete delete")])
def test_words_that_cannot_be_trusted_are_not_a_command(monkeypatch, client, cloud, add_on, listening, said):
    hears(monkeypatch, (said, "The same words over and over."))
    out = post(client, listening, "slipstream")
    assert (out["wake"], out["text"], out["raw_text"], len(cloud)) == ("unsure", "", said, 1)
    hears(monkeypatch, ("Hey Pilot, stop", "distorts"))
    if listening:
        assert post(client, listening, "slipstream")["wake"] == "stop"         # stopping is always the safe direction


def test_a_broken_local_engine_is_reported_and_nothing_goes_to_the_cloud_instead(monkeypatch, client, cloud, add_on):
    hears(monkeypatch, wake_ear.Unavailable("No speech recognition could load."))
    assert post(client, "open", "web")["wake"] == "unavailable"
    r = client.post("/api/v1/voice/transcribe", files={"audio": ("s.wav", io.BytesIO(b"RIFFx"), "audio/wav")},
                    headers={"X-Equal-Surface": "slipstream"})
    assert r.status_code == 503 and "could load" in r.json()["detail"] and len(cloud) == 1


def test_the_typed_phrase_is_taken_off_too():
    from app import chain, instant
    from app.textutil import strip_address
    assert strip_address("Hey Pilot, open YouTube") == chain.strip_wake("hey pilot open YouTube") == "open YouTube"
    assert len(chain.split("Hey Pilot, open YouTube, GitHub and Maps")) == 3
    assert instant.screen_request(chain.strip_wake("Hey Pilot, open Varun Mayya channel."))


def test_the_nickname_is_saved_checked_and_repaired(client):
    assert client.put("/api/v1/ui", json={"nickname": "  Jarvis "}).json()["nickname"] == "Jarvis"
    assert client.get("/api/v1/voice/wake").json()["phrase"] == "Jarvis"
    r = client.put("/api/v1/ui", json={"nickname": "R2D2"})
    assert r.status_code == 422 and "letters" in r.json()["detail"]
    assert ui_prefs.get()["nickname"] == "Jarvis"
    client.put("/api/v1/ui", json={"greeting": "Yo", "wake_slipstream": False})
    w = client.get("/api/v1/voice/wake").json()
    assert (w["greeting"], w["slipstream"]) == ("Yo", False)
    assert client.put("/api/v1/ui", json={"greeting": "stop"}).status_code == 422


def test_english_only_pins_speech_to_english_on_every_path(monkeypatch, client, add_on):
    client.put("/api/v1/ui", json={"language": "en"})
    monkeypatch.setattr(voice, "configured", lambda: True)
    asked = []

    async def sarvam(audio, filename, content_type, language, terms, timeout):
        asked.append(language)
        return {"transcript": said[0], "language_code": "en-IN"}
    monkeypatch.setattr(voice, "_sarvam_stt", sarvam)
    monkeypatch.setattr(voice.settings, "voice_provider", "sarvam")
    said = ["open Chrome"]
    assert post(client, "", "phone", language="te-IN")["text"] == "open Chrome"
    said[0] = "క్రోమ్ తెరువు"                                                  # not English: dropped and explained, not translated
    out = post(client, "", "phone")
    assert out["text"] == "" and "English only" in out["message"] and asked == ["en-IN", "en-IN"]

    async def create(**options):
        assert options["language"] == "en"
        return SimpleNamespace(text=said[0])
    monkeypatch.setattr(voice.settings, "voice_provider", "openai")
    monkeypatch.setattr(voice, "_openai", lambda t: SimpleNamespace(audio=SimpleNamespace(transcriptions=SimpleNamespace(create=create))))
    out = post(client, "", "phone")
    assert out["text"] == "" and "English only" in out["message"]
    hears(monkeypatch, "open Maps")
    assert post(client, "", "web", language="hi-IN")["model"] == "whisper fake"


def test_english_only_answers_in_english(client):
    from app import lang, persona
    client.put("/api/v1/ui", json={"language": "en"})
    assert lang.allowed() == ["en-IN"] and "Always reply in English" in lang.prompt("mujhe paanch sau rupaye batao")
    client.put("/api/v1/ui", json={"language": "hi"})
    assert "Always reply in English" not in lang.prompt("hello") and "Hindi" in persona.personal()


def test_the_ear_talks_to_its_process_and_reports_a_crash(monkeypatch, tmp_path):
    fake = tmp_path / "ear.py"
    fake.write_text("import sys,json\nwhile h := sys.stdin.buffer.readline():\n    a = json.loads(h); d = sys.stdin.buffer.read(a['bytes'])\n"
                    "    if d == b'die': sys.exit(1)\n"
                    "    print(json.dumps({'text': a['name'] + str(len(d)), 'engine': 'whisper', 'model': 'm', 'note': 'why'}), flush=True)\n")
    monkeypatch.setattr(wake_ear, "installed", lambda: True)
    monkeypatch.setattr(wake_ear.speech_engines, "venv_python", lambda: sys.executable)
    monkeypatch.setattr(wake_ear, "FOLDER", tmp_path)

    async def go():
        ear = wake_ear.Ear()
        try:
            assert await ear.hear(b"\n\n12", "Pilot", "moonshine") == ("Pilot4", "", "whisper", "m")
            assert ear.using == {"engine": "whisper", "model": "m", "note": "why"}      # what really runs, not what was asked for
            with pytest.raises(wake_ear.Unavailable):
                await ear.hear(b"die", "Pilot", "moonshine")
            assert (await ear.hear(b"1", "Pilot", "moonshine")).text == "Pilot1"             # it starts again by itself
        finally:
            ear.close()
        await asyncio.sleep(0.2)                                         # let Windows close the pipes
    asyncio.run(go())
    monkeypatch.setattr(wake_ear, "installed", lambda: False)
    with pytest.raises(wake_ear.Unavailable):
        asyncio.run(wake_ear.Ear().hear(b"1", "Pilot", "moonshine"))


def test_a_phone_uses_this_computers_engine_when_no_speech_service_is_connected(monkeypatch):
    from fastapi.testclient import TestClient

    from app import main, voice, wake_ear

    async def hear(wav, nickname, engine, timeout=0, fallback=True):
        return wake_ear.Heard("open YouTube", "", "moonshine", "m")
    monkeypatch.setattr(voice, "configured", lambda: False)
    monkeypatch.setattr(wake_ear, "installed", lambda: True)
    monkeypatch.setattr(wake_ear.ear, "hear", hear)
    r = TestClient(main.app).post("/api/v1/voice/transcribe", headers={"X-Equal-Device": "phone"}, files={"audio": ("a.wav", b"x", "audio/wav")})
    assert (r.status_code, r.json()["text"]) == (200, "open YouTube")


@pytest.mark.parametrize("was,status,sent", [(True, 503, 0), (False, 200, 1)])
def test_a_broken_or_repairing_engine_never_sends_the_recording_online(monkeypatch, was, status, sent):
    from fastapi.testclient import TestClient

    from app import main, speech_engines, voice, wake_ear
    online = []

    async def cloud(*a, **k):
        online.append(1)
        return {"text": "hi", "language_code": "en-IN"}
    monkeypatch.setattr(voice, "configured", lambda: True)
    monkeypatch.setattr(voice, "transcribe", cloud)
    monkeypatch.setattr(wake_ear, "installed", lambda: False)
    monkeypatch.setattr(speech_engines, "was_installed", lambda: was)
    r = TestClient(main.app).post("/api/v1/voice/transcribe", headers={"X-Equal-Surface": "web", "X-Equal-Mic": "3"}, files={"audio": ("a.wav", b"x", "audio/wav")})
    assert (r.status_code, len(online)) == (status, sent)
