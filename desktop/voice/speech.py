"""Speaking: Kokoro on this PC when its model is there, else the built-in Windows voice. Can be cut off at any moment."""
from __future__ import annotations

import os
import queue
import subprocess
import sys
import threading
import time

import core

_SAPI = ("Add-Type -AssemblyName System.Speech; "
         "(New-Object System.Speech.Synthesis.SpeechSynthesizer).Speak([Console]::In.ReadToEnd())")


def kokoro_engine():
    """text -> (samples, rate), or None. Chosen with VOICE_TTS=kokoro: it sounds better but on a CPU takes about 3 s per
    second of speech (measured), so the Windows voice is the default."""
    if os.getenv("VOICE_TTS", "windows").lower() != "kokoro":
        return None
    try:
        import sherpa_onnx

        import models
        d = models.kokoro()
        tts = sherpa_onnx.OfflineTts(sherpa_onnx.OfflineTtsConfig(model=sherpa_onnx.OfflineTtsModelConfig(
            kokoro=sherpa_onnx.OfflineTtsKokoroModelConfig(model=str(d / "model.int8.onnx"), voices=str(d / "voices.bin"),
                                                           tokens=str(d / "tokens.txt"), data_dir=str(d / "espeak-ng-data"),
                                                           lexicon=str(d / "lexicon-us-en.txt"), lang="en-us"),
            num_threads=4)))
    except Exception as e:  # noqa: BLE001 - the Windows voice still works
        print(f"[voice] Kokoro unavailable, using the Windows voice: {e}", flush=True)
        return None
    sid = int(os.getenv("VOICE_SPEAKER", "0"))

    def make(text: str):
        a = tts.generate(text, sid=sid)
        return a.samples, a.sample_rate
    if not len(make("Ready.")[0]):                       # it fails by returning nothing: never go silent
        print("[voice] Kokoro made no audio, using the Windows voice", flush=True)
        return None
    return make


class Speaker:
    """One queue, one playback thread: replies never talk over each other, and `cancel()` silences them."""

    def __init__(self, engine=None) -> None:
        self._engine = engine
        self._queue: queue.Queue = queue.Queue()
        self._cancel = threading.Event()
        self._proc: subprocess.Popen | None = None
        self.saying = ""
        self.ended = 0.0                                 # when it last fell silent (time.monotonic)
        self._pending = 0
        self._lock = threading.Lock()
        threading.Thread(target=self._work, daemon=True).start()

    def busy(self) -> bool:
        return self._pending > 0

    def say(self, text: str) -> None:
        parts = core.sentences(text[:1500])
        with self._lock:
            self._cancel.clear()
            self.saying = text
            self._pending += len(parts)
        for part in parts:
            self._queue.put(part)

    def cancel(self) -> None:
        with self._lock:
            self._cancel.set()
            while not self._queue.empty():
                self._queue.get_nowait()
                self._pending -= 1
            self.ended = time.monotonic()
        if self._proc and self._proc.poll() is None:
            self._proc.kill()

    def _work(self) -> None:
        while True:
            part = self._queue.get()
            try:
                if not self._cancel.is_set():
                    self._play(part)
            except Exception as e:  # noqa: BLE001 - a lost audio device must not end the thread
                print(f"[voice] could not play: {e}", flush=True)
            finally:
                with self._lock:
                    self._pending -= 1
                    self.ended = time.monotonic()

    def _play(self, part: str) -> None:
        if self._engine:
            import sounddevice as sd
            samples, rate = self._engine(part)
            step = rate // 20                                   # 50 ms, so cancel is heard at once
            with sd.OutputStream(samplerate=rate, channels=1, dtype="float32") as out:
                for i in range(0, len(samples), step):
                    if self._cancel.is_set():
                        out.abort()
                        return
                    import numpy as np
                    out.write(np.asarray(samples[i:i + step], dtype="float32"))
        elif sys.platform == "win32":
            self._proc = subprocess.Popen(["powershell", "-NoProfile", "-Command", _SAPI], stdin=subprocess.PIPE, text=True,
                                          creationflags=subprocess.CREATE_NO_WINDOW)   # text on stdin: never a command
            self._proc.communicate(part, timeout=90)
