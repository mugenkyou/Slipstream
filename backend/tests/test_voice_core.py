"""The voice daemon's decisions (desktop/voice/core.py): wake phrase, stop word, utterance cutting."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "desktop" / "voice"))
import core  # noqa: E402


@pytest.mark.parametrize("heard,expected", [
    ("Hey Pilot, open YouTube.", ("ask", "open YouTube.")), ("hey pilot what's the time", ("ask", "what's the time")),
    ("Hey Pilot.", ("listen", "")), ("Hey Pilot, stop.", ("stop", "")), ("Stop!", ("stop", "")),
    ("Pilot is a good name.", ("ignore", "")), ("I spoke to Pilot yesterday", ("ignore", "")), ("", ("ignore", "")),
    ("open YouTube", ("ignore", "")), ("I was telling him about the pilot", ("ignore", "")),
    ("they said stop sending the money", ("ignore", ""))])
def test_only_speech_addressed_to_it_is_acted_on(heard, expected):
    assert core.decide(heard, False) == expected


def test_after_the_name_alone_the_next_sentence_is_the_command():
    assert core.decide("open YouTube", True) == ("ask", "open YouTube")


def test_utterances_end_on_silence_and_noise_blips_are_dropped():
    cut = core.Utterances(frame_s=0.1, end_after_s=0.3)
    assert [cut.feed(i, 0.0) for i in range(5)] == [None] * 5          # silence never starts one
    out = [cut.feed(i, level) for i, level in enumerate([0.5] * 4 + [0.0] * 3, 5)]
    assert out[-1] == list(range(2, 12)) and out[:-1] == [None] * 6
    assert [cut.feed(i, level) for i, level in enumerate([0.5] + [0.0] * 3)][-1] is None


@pytest.mark.parametrize("heard,expected", [
    ("Hey Pilot, stop.", ("stop", "")), ("stop", ("stop", "")), ("the weather is sunny", ("ignore", "")),
    ("Hey Pilot, open Maps", ("ask", "open Maps"))])
def test_only_stop_or_the_name_interrupts_a_reply(heard, expected):
    assert core.while_speaking(heard, "Today the weather is sunny.") == expected


def test_our_own_words_coming_back_do_not_stop_us():
    assert core.while_speaking("stop", "The bus will stop here.") == ("ignore", "")


def test_long_replies_are_spoken_in_pieces():
    out = core.sentences("One. Two! " + "word " * 100)
    assert out[:2] == ["One.", "Two!"] and all(len(p) <= 240 for p in out) and len(out) > 3


def test_a_stop_is_sent_while_a_request_is_still_running():
    import threading

    import daemon

    release, calls, said = threading.Event(), [], []

    class Backend:
        def ask(self, command):
            calls.append(command)
            release.wait(2)
            return "late answer"

        def stop(self):
            calls.append("stop")
            return "Stopped."

    class Quiet:
        saying = ""
        busy = staticmethod(lambda: False)
        cancel = staticmethod(lambda: None)
        say = staticmethod(said.append)

    talk = daemon.Conversation(Backend(), Quiet())
    talk.heard("Hey Pilot, do a long thing")
    talk.heard("Hey Pilot, stop")
    deadline = threading.Event()
    deadline.wait(0.3)
    release.set()
    deadline.wait(0.3)
    assert calls == ["do a long thing", "stop"] and said == ["Stopped."]          # the stale answer is not spoken


def test_a_model_with_the_wrong_checksum_is_deleted_and_not_loaded(tmp_path, monkeypatch):
    import models
    monkeypatch.setattr(models, "HERE", tmp_path)
    (tmp_path / "speaker.onnx").write_bytes(b"not the model")
    with pytest.raises(RuntimeError, match="checksum"):
        models.fetch("speaker.onnx")
    assert not (tmp_path / "speaker.onnx").exists()


def test_the_voiceprint_is_stored_protected_and_can_be_deleted(tmp_path, monkeypatch):
    import voiceid
    monkeypatch.setattr(voiceid, "PRINT", tmp_path / "v.bin")
    voiceid.save([[1.0, 0.0], [1.0, 0.0]])
    assert voiceid.is_owner([0.9, 0.1]) and not voiceid.is_owner([0.0, 1.0])
    if sys.platform == "win32":
        assert b"1.0" not in voiceid.PRINT.read_bytes()
    voiceid.forget()
    assert not voiceid.enrolled()


@pytest.fixture
def talk(monkeypatch):
    """A conversation with a hand-moved clock, a speaker that says when it is done, and requests that run at once."""
    import types

    import daemon
    clock = types.SimpleNamespace(now=100.0)
    monkeypatch.setattr(daemon, "time", types.SimpleNamespace(monotonic=lambda: clock.now))
    monkeypatch.setattr(daemon.threading, "Thread",
                        lambda target, args=(), **_: types.SimpleNamespace(start=lambda: target(*args)))
    asked, said = [], []
    speaker = types.SimpleNamespace(saying="", ended=0.0, talking=False, cancel=lambda: None)
    speaker.busy = lambda: speaker.talking
    speaker.say = lambda text: (said.append(text), setattr(speaker, "saying", text))
    backend = types.SimpleNamespace(nickname="Pilot", ask=lambda c: asked.append(c) or "Done.", stop=lambda: asked.append("stop") or "Stopped.")
    t = daemon.Conversation(backend, speaker)
    t.clock, t.asked, t.said, t.State = clock, asked, said, daemon.State
    return t


def test_the_phrase_alone_says_yes_and_opens_a_short_window(talk):
    assert talk.heard("Hey Pilot.") == "listen" and talk.said == ["Yes?"] and talk.state is talk.State.ACTIVE
    talk.clock.now += 5
    assert talk.heard("open Chrome") == "ask" and talk.asked == ["open Chrome"]
    assert talk.state is talk.State.IDLE and talk.heard("close Chrome") == "ignore"            # one request, then idle again


def test_the_window_closes_by_itself(talk):
    talk.heard("Hey Pilot")
    talk.clock.now += 9
    assert talk.heard("open Chrome") == "ignore" and talk.state is talk.State.IDLE and not talk.asked


def test_a_command_begun_in_time_counts_even_if_recognizing_it_was_slow(talk):
    talk.heard("Hey Pilot")
    talk.clock.now += 12
    assert talk.heard("open Chrome", started=107.0) == "ask"


def test_noise_and_our_own_yes_neither_run_nor_renew_the_window(talk):
    talk.heard("Hey Pilot")
    talk.speaker.talking = True
    assert talk.heard("Yes?") == "ignore"
    talk.speaker.talking, talk.speaker.ended = False, 101.0
    talk.clock.now = 103.0
    assert [talk.heard(x) for x in ("", "...", "Thank you.")] == ["ignore"] * 3 and talk.said == ["Yes?"]
    assert talk.heard("open Chrome") == "ask"
    talk.heard("Hey Pilot")
    talk.heard("")
    talk.clock.now += 9
    assert talk.heard("open Maps") == "ignore"


def test_a_command_spoken_over_yes_is_kept(talk):
    talk.heard("Hey Pilot")
    talk.speaker.talking = True
    assert talk.heard("open Chrome") == "ask"


def test_a_reply_that_mentions_the_phrase_does_not_wake_it(talk):
    talk.speaker.saying, talk.speaker.talking = "Say hey pilot open Chrome to start.", True
    assert talk.heard("Hey Pilot open Chrome") == "ignore" and not talk.asked


def test_push_to_talk_needs_no_phrase_and_leaves_no_window_behind(talk):
    assert talk.heard("open Chrome", addressed=True) == "ask"
    assert talk.heard("open Maps") == "ignore"


def test_unsure_words_are_asked_for_again_but_stop_still_stops(talk):
    assert talk.heard("Hey Pilot, delete it", unsure="distorts") == "unsure" and talk.asked == []
    assert talk.heard("open Chrome") == "ask"                                 # the next sentence needs no phrase
    assert talk.heard("Hey Pilot, stop", unsure="distorts") == "stop"


def test_a_new_nickname_replaces_the_old_one(talk):
    talk.backend.nickname = "Jarvis"
    assert talk.heard("Hey Pilot, open Chrome") == "ignore" and talk.heard("Hey Jarvis, open Chrome") == "ask"


@pytest.mark.parametrize("said,owner,expected", [("Hey Pilot, open Chrome", False, []), ("Hey Pilot, open Chrome", True, ["open Chrome"]),
                                                 ("Hey Pilot, stop", False, ["stop"])])
def test_voice_id_still_guards_commands_but_not_stop(monkeypatch, talk, said, owner, expected):
    import daemon
    monkeypatch.setattr(daemon.speech, "Speaker", lambda engine: talk.speaker)
    monkeypatch.setattr(daemon.speech, "kokoro_engine", lambda: None)
    monkeypatch.setattr(daemon, "Backend", lambda: talk.backend)
    monkeypatch.setattr(daemon, "Conversation", lambda *_: talk)
    class Hear:
        wanted = engine = talk.backend.engine = "moonshine"
        fallback = talk.backend.fallback = True

        def __init__(self, *_):
            pass

        def __call__(self, audio, name):
            return said, ""
    monkeypatch.setattr(daemon.stt, "Recognizer", Hear)
    monkeypatch.setattr(daemon, "utterances", lambda push_to_talk: [[0.0] * 16000])
    monkeypatch.setattr(daemon.voiceid, "enrolled", lambda: True)
    monkeypatch.setattr(daemon.voiceid, "Embedder", lambda: lambda audio: [1.0])
    monkeypatch.setattr(daemon.voiceid, "is_owner", lambda e: owner)
    daemon.listen(False)
    assert talk.asked == expected
