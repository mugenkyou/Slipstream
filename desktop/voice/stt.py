"""Speech to text on this PC: one recording in, the words out. Moonshine by default, Whisper as the alternative.

The engine is chosen in Settings > Voice and audio (`stt_engine`). If it cannot load, the other one is used when it is installed
and the user allows it (`stt_fallback`), and the reason is reported; nothing is downloaded here and nothing goes to the cloud: `Recognizer.engine` always names the engine that really runs. Neither gives a calibrated confidence, so none is
invented: `Heard.unsure` is a reason only when the recording or the text itself shows that something went wrong."""
from __future__ import annotations

import io
import os
import re
from typing import NamedTuple

import core

RATE = 16000
MOONSHINE, WHISPER = "moonshine", "whisper"
# "en" is what is tested, and all Moonshine knows. Whisper with VOICE_STT_MODEL=small and VOICE_LANGUAGE=hi or te is untested.
LANGUAGE = os.getenv("VOICE_LANGUAGE", "en")
MAX_S = 30                       # the microphone code cuts a sentence here, so a clip this long is half a sentence
SPEECH_LEVEL = 0.01              # a 30 ms frame at least this loud may be speech


class Heard(NamedTuple):
    text: str                    # exactly what the engine returned
    unsure: str = ""             # why it should not be acted on; "" when nothing looks wrong


def samples(source):
    """Any recording (path, bytes, open file) or 16 kHz mono samples -> 16 kHz mono float32."""
    import numpy as np
    if isinstance(source, np.ndarray):
        return source.astype(np.float32, copy=False)
    import av
    if isinstance(source, bytes):
        source = io.BytesIO(source)
    with av.open(source if hasattr(source, "read") else str(source), mode="r", metadata_errors="ignore") as f:
        # the channels are averaged here: its own "mono" makes the same sound on both channels 41% louder, which can distort
        to_16k = av.AudioResampler(format="fltp", rate=RATE)
        parts = [out.to_ndarray().mean(0) for frame in f.decode(audio=0) for out in to_16k.resample(frame)]
        parts += [out.to_ndarray().mean(0) for out in to_16k.resample(None)]               # the resampler's last few samples
    return np.concatenate(parts) if parts else np.zeros(0, np.float32)


def voiced_seconds(audio) -> float:
    import numpy as np
    frame = RATE * 30 // 1000
    n = len(audio) // frame
    return float((np.sqrt((audio[:n * frame].reshape(n, frame) ** 2).mean(1)) >= SPEECH_LEVEL).sum() * 0.03) if n else 0.0


def doubt(audio, text: str) -> str:
    """Why this transcript should not be trusted, or ""."""
    import numpy as np
    words = core.words(text)
    if not words:
        return ""                                            # nothing was recognized: nothing will be done either
    if len(audio) >= (MAX_S - 0.5) * RATE:
        return "That went on too long, so the end is missing."
    if len(audio) and float((np.abs(audio) >= 0.999).mean()) > 0.02:
        return "The microphone is too loud and distorts."
    if len(words) > 8 and len(words) / max(len(audio) / RATE, 0.1) > 6:
        return "More words than anyone can say in that time."
    if re.search(r"\b(\w+(?: \w+){0,24}?)(?: \1){2,}\b", " ".join(words)) and len(words) > 8:
        return "The same words over and over."
    return ""


def _moonshine():
    if LANGUAGE != "en":
        raise RuntimeError(f"Moonshine is English only here and VOICE_LANGUAGE is {LANGUAGE}")
    import models
    import numpy as np
    from moonshine_voice import ModelArch, Transcriber
    size = os.getenv("VOICE_MOONSHINE_MODEL", "medium")
    arch = {"medium": ModelArch.MEDIUM_STREAMING, "small": ModelArch.SMALL_STREAMING, "tiny": ModelArch.TINY_STREAMING}[size]
    # We hand over one finished sentence, so its own cutting is off; its default token limit truncates fast speech.
    engine = Transcriber(models.moonshine(arch), arch, options={
        "vad_threshold": 0, "vad_max_segment_duration": 60, "max_tokens_per_second": 13, "return_audio_data": "false"})

    # It loses the first and last word when speech touches the edge of the recording (word errors on 30 clips of lecture speech
    # went from 36% to 23% with this silence added), and more of it at the end stops it from rambling on.
    before, after = np.zeros(RATE * 3 // 10, np.float32), np.zeros(RATE * 6 // 10, np.float32)

    def run(audio, name: str) -> str:
        audio = np.concatenate([before, audio, after])
        return " ".join(line.text.strip() for line in engine.transcribe_without_streaming(audio, RATE).lines).strip()
    return run, f"{size}-streaming-en"


def _whisper():
    import models
    size = os.getenv("VOICE_STT_MODEL", "base.en" if LANGUAGE == "en" else "small")
    # only what is already here: install.py is the one place that downloads
    folder = models.speech_engines.model_folder(WHISPER)
    if size == "base.en" and not folder:
        raise RuntimeError(models.NOT_INSTALLED.format("Whisper"))
    from faster_whisper import WhisperModel
    model = WhisperModel(str(folder) if size == "base.en" else size, device="cpu", compute_type="int8", local_files_only=True)

    def run(audio, name: str) -> str:                        # the nickname is not given as a hint: that can put it where it was not said
        segments, _ = model.transcribe(audio, language=LANGUAGE, beam_size=5, vad_filter=True, condition_on_previous_text=False)
        return " ".join(s.text.strip() for s in segments if s.no_speech_prob < 0.6).strip()
    return run, size


ENGINES = {MOONSHINE: _moonshine, WHISPER: _whisper}


class Recognizer:
    def __init__(self, wanted: str = MOONSHINE, fallback: bool = True) -> None:
        """Loads `wanted`, or with `fallback` the other engine when it cannot. Raises RuntimeError when none loads."""
        self.wanted = wanted = wanted if wanted in ENGINES else MOONSHINE
        self.fallback = fallback
        failed = {}
        for name in (wanted, *(e for e in ENGINES if fallback and e != wanted)):
            try:
                self._run, self.model = ENGINES[name]()
            except Exception as e:  # noqa: BLE001 - a missing package, a failed download, a bad file: say which and try the other
                failed[name] = f"{type(e).__name__}: {e}"
                print(f"[stt] {name} could not load: {failed[name]}", flush=True)
                continue
            self.engine, self.note = name, failed.get(wanted, "")
            print(f"[stt] using {name} ({self.model})" + (f" INSTEAD OF {wanted}" if self.note else ""), flush=True)
            return
        raise RuntimeError("No speech recognition could load. " + "; ".join(f"{k}: {v}" for k, v in failed.items()))

    def __call__(self, source, name: str = core.wake.DEFAULT) -> Heard:
        audio = samples(source)
        if voiced_seconds(audio) < 0.1:                      # silence: nothing to recognize, nothing to invent
            return Heard("")
        text = self._run(audio, name)
        return Heard(text, doubt(audio, text))


if __name__ == "__main__":        # install.py's test: python stt.py --engine moonshine recording.flac
    import sys
    hear = Recognizer(sys.argv[2], fallback=False)
    print(hear(sys.argv[3]).text)
