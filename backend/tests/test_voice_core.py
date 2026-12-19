"""The voice daemon's decisions (desktop/voice/core.py): wake phrase, stop word, utterance cutting."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "desktop" / "voice"))
import core  # noqa: E402


@pytest.mark.parametrize("heard,expected", [
    ("Hey Slipstream, open YouTube.", ("ask", "open YouTube.")), ("hey slip stream what's the time", ("ask", "what's the time")),
    ("Hey Slipstream.", ("listen", "")), ("Hey Slipstream, stop.", ("stop", "")), ("Stop!", ("stop", "")),
    ("open YouTube", ("ignore", "")), ("I was telling him about the slipstream", ("ignore", "")),
    ("they said stop sending the money", ("ignore", ""))])
def test_only_speech_addressed_to_it_is_acted_on(heard, expected):
    assert core.decide(heard, False) == expected


def test_after_the_name_alone_the_next_sentence_is_the_command():
    assert core.decide("open YouTube", True) == ("ask", "open YouTube")


def test_utterances_end_on_silence_and_noise_blips_are_dropped():
    cut = core.Utterances(frame_s=0.1, end_after_s=0.3)
    assert [cut.feed(i, 0.0) for i in range(5)] == [None] * 5          # silence never starts one
    out = [cut.feed(i, level) for i, level in enumerate([0.5] * 4 + [0.0] * 3)]
    assert out[-1] == list(range(7)) and out[:-1] == [None] * 6
    assert [cut.feed(i, level) for i, level in enumerate([0.5] + [0.0] * 3)][-1] is None


@pytest.mark.parametrize("heard,expected", [
    ("Hey Slipstream, stop.", ("stop", "")), ("stop", ("stop", "")), ("the weather is sunny", ("ignore", "")),
    ("Hey Slipstream, open Maps", ("ask", "open Maps"))])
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
    talk.heard("Hey Slipstream, do a long thing")
    talk.heard("Hey Slipstream, stop")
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
