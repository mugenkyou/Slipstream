"""Optional Voice ID: answer only the enrolled voice.

It is a convenience filter, not authentication: a recording of you passes it. It approves nothing; risky actions still
wait for a tap. The voiceprint is a list of numbers (not audio), encrypted for your Windows account."""
from __future__ import annotations

import ctypes
import json
import os
import sys
from ctypes import wintypes
from pathlib import Path

import core

PRINT = Path(os.getenv("SLIPSTREAM_VOICEPRINT") or Path.home() / ".slipstream" / "voiceprint.bin")
THRESHOLD = float(os.getenv("VOICE_ID_THRESHOLD", "0.5"))


class _Blob(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_char))]


def _dpapi(data: bytes, protect: bool) -> bytes:
    """Windows encrypts for the signed-in user, so there is no key of ours to store."""
    if sys.platform != "win32":
        return data
    buf = ctypes.create_string_buffer(data, len(data))
    src, out = _Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))), _Blob()
    fn = ctypes.windll.crypt32.CryptProtectData if protect else ctypes.windll.crypt32.CryptUnprotectData
    if not fn(ctypes.byref(src), None, None, None, None, 0, ctypes.byref(out)):
        raise OSError("Windows could not protect the voiceprint")
    try:
        return ctypes.string_at(out.data, out.size)
    finally:
        ctypes.windll.kernel32.LocalFree(out.data)


class Embedder:
    def __init__(self) -> None:
        import sherpa_onnx

        import models
        self._x = sherpa_onnx.SpeakerEmbeddingExtractor(
            sherpa_onnx.SpeakerEmbeddingExtractorConfig(model=str(models.speaker()), num_threads=1))

    def __call__(self, audio, rate: int = 16000) -> list[float]:
        stream = self._x.create_stream()
        stream.accept_waveform(rate, audio)
        stream.input_finished()
        return list(self._x.compute(stream))


def enrolled() -> bool:
    return PRINT.exists()


def save(embeddings: list[list[float]]) -> None:
    mean = [sum(col) / len(col) for col in zip(*embeddings, strict=True)]
    PRINT.parent.mkdir(parents=True, exist_ok=True)
    PRINT.write_bytes(_dpapi(json.dumps(mean).encode(), True))


def forget() -> None:
    PRINT.unlink(missing_ok=True)


def is_owner(embedding: list[float]) -> bool:
    return core.similarity(json.loads(_dpapi(PRINT.read_bytes(), False)), embedding) >= THRESHOLD
