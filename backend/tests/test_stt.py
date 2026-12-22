"""Speech to text on this PC (desktop/voice/stt.py): reading audio, choosing the engine, falling back, and doubting bad results.

The engines themselves are replaced here. test_the_real_engines runs them when the voice add-on is installed:
    STT_REAL=1 python -m pytest -q tests/test_stt.py"""
import io
import json
import os
import subprocess
import sys
import wave
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
VOICE = Path(__file__).resolve().parents[2] / "desktop" / "voice"
sys.path.insert(0, str(VOICE))
import core  # noqa: E402
import stt  # noqa: E402


def tone(seconds=1.0, rate=16000, level=0.2):
    return (level * np.sin(2 * np.pi * 440 * np.arange(int(seconds * rate)) / rate)).astype(np.float32)


def wav(channels, rate):
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(len(channels))
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes((np.stack(channels, 1) * 32767).astype("<i2").tobytes())
    return out.getvalue()


@pytest.fixture
def engines(monkeypatch):
    """Both engines, replaced: what each says, and an exception to fail with while loading."""
    says = {"moonshine": "open Chrome", "whisper": "open Chrome", "calls": []}

    def make(name):
        def load():
            if isinstance(says[name], Exception):
                raise says[name]

            def run(audio, nickname):
                says["calls"].append(name)
                return says[name]
            return run, f"fake-{name}"
        return load
    monkeypatch.setattr(stt, "ENGINES", {n: make(n) for n in ("moonshine", "whisper")})
    return says


@pytest.mark.parametrize("rate", [8000, 16000, 44100, 48000])
@pytest.mark.parametrize("channels", [1, 2])
def test_any_recording_becomes_16_khz_mono_with_nothing_lost(rate, channels):
    pytest.importorskip("av")
    audio = stt.samples(wav([tone(rate=rate)] * channels, rate))
    assert audio.dtype == np.float32 and audio.ndim == 1
    assert abs(len(audio) - 16000) <= 32                                    # the last samples are not left in the resampler
    assert abs(float(np.abs(audio[1000:-1000]).max()) - 0.2) < 0.02         # neither louder nor quieter
    assert np.argmax(np.abs(np.fft.rfft(audio[:16000]))) == pytest.approx(440, abs=2)       # and not faster or slower


def test_silence_and_empty_audio_never_reach_an_engine(engines):
    hear = stt.Recognizer()
    for audio in (np.zeros(0, np.float32), np.zeros(16000, np.float32), np.full(16000, 0.002, np.float32)):
        assert hear(audio) == ("", "")
    assert engines["calls"] == []


def test_moonshine_is_the_default_and_whisper_can_be_chosen(engines):
    assert (stt.Recognizer().engine, stt.Recognizer("whisper").engine, stt.Recognizer("nonsense").engine) == ("moonshine", "whisper", "moonshine")
    assert stt.Recognizer("whisper")(tone()).text == "open Chrome" and engines["calls"] == ["whisper"]


def test_a_fallback_says_so_and_says_why(engines, capsys):
    engines["moonshine"] = OSError("model file is damaged")
    hear = stt.Recognizer("moonshine")
    assert (hear.engine, hear.model, hear.wanted) == ("whisper", "fake-whisper", "moonshine")
    assert "model file is damaged" in hear.note and "INSTEAD OF moonshine" in capsys.readouterr().out
    engines["whisper"] = ImportError("no faster_whisper")
    with pytest.raises(RuntimeError, match="model file is damaged.*no faster_whisper"):
        stt.Recognizer("moonshine")


def test_noise_around_the_words_changes_nothing_before_the_engine(engines):
    noisy = tone() + np.random.default_rng(1).normal(0, 0.02, 16000).astype(np.float32)
    assert stt.Recognizer()(noisy) == ("open Chrome", "")


@pytest.mark.parametrize("text,audio,why", [
    ("open Chrome", tone(), ""), ("no no no", tone(2), ""), ("go to the next one and the next one after that", tone(3), ""),
    ("", tone(), ""),
    ("open Chrome", np.ones(16000, np.float32), "distorts"),
    ("send it to", tone(30), "too long"),
    ("And I think it's a good thing. And I think it's a good thing. And I think it's a good thing.", tone(14), "over and over"),
    ("one two three four five six seven eight nine ten eleven twelve", tone(1), "More words")])
def test_only_visible_trouble_makes_a_transcript_unsure(engines, text, audio, why):
    engines["moonshine"] = text
    heard = stt.Recognizer()(audio)
    assert heard.text == text and (why in heard.unsure if why else heard.unsure == "")            # the words are never rewritten


def test_the_start_and_the_soft_end_of_a_sentence_are_kept():
    cut = core.Utterances(threshold=0.012, frame_s=0.03)
    levels = [0.001] * 20 + [0.006] * 5 + [0.05] * 20 + [0.008] * 10 + [0.001] * 40       # soft start, loud, soft end
    said = next(s for s in (cut.feed(i, level) for i, level in enumerate(levels)) if s)
    assert said[0] <= 20 and {*range(20, 55)} <= set(said)


def test_a_short_pause_does_not_cut_a_sentence_in_two():
    cut = core.Utterances(frame_s=0.03)
    levels = [0.05] * 20 + [0.0] * 23 + [0.05] * 20 + [0.0] * 40                           # a pause of 0.7 s
    assert len([s for s in (cut.feed(i, level) for i, level in enumerate(levels)) if s]) == 1


@pytest.mark.parametrize("noise", [0.0, 0.007, 0.009, 0.011])
def test_stop_is_heard_at_once_in_steady_noise(noise):
    cut = core.Utterances()
    levels = [noise] * 100 + [0.08] * 25 + [noise] * 1100
    ended = next(i for i, level in enumerate(levels) if cut.feed(i, level))
    assert (ended - 125) * 0.03 < 1


def test_the_ear_answers_for_each_recording_and_survives_a_bad_one(tmp_path):
    pytest.importorskip("av")
    (tmp_path / "run.py").write_text(f"""import sys; sys.path[:0] = [{str(VOICE)!r}]
import ear, stt
def load(name):
    def run(audio, nickname):
        if len(audio) > 20000: raise ValueError("bad")
        return name + " heard " + nickname
    return lambda: (run, "fake")
stt.ENGINES = {{n: load(n) for n in ("moonshine", "whisper")}}
ear.main()""", encoding="utf-8")
    good, bad = wav([tone()], 16000), wav([tone(2)], 16000)
    asks = b"".join(json.dumps({"bytes": len(a), "name": "Pilot", "engine": e}).encode() + b"\n" + a
                    for a, e in ((b"", "moonshine"), (good, "moonshine"), (bad, "moonshine"), (b"not audio", "moonshine"), (good, "whisper")))
    p = subprocess.run([sys.executable, str(tmp_path / "run.py")], input=asks, capture_output=True, timeout=60)
    empty, first, failed, unreadable, other = [json.loads(line) for line in p.stdout.splitlines()]
    assert empty["engine"] == "moonshine" and first["text"] == "moonshine heard Pilot"
    assert "ValueError" in failed["error"] and unreadable["error"]
    assert (other["text"], other["engine"]) == ("whisper heard Pilot", "whisper")


@pytest.mark.skipif(not os.getenv("STT_REAL"), reason="needs the voice add-on and its models")
@pytest.mark.parametrize("engine", ["moonshine", "whisper"])
def test_the_real_engines(engine):
    clip = VOICE.parents[1] / "moonshine" / "test-assets" / "two_cities.wav"
    if not clip.exists():
        pytest.skip("no sample recording")
    hear = stt.Recognizer(engine)
    assert hear.engine == engine
    assert "best of times" in hear(clip).text.lower()
    assert hear(np.random.default_rng(1).normal(0, 0.003, 32000).astype(np.float32)) == ("", "")
