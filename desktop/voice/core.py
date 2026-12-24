"""The voice daemon's decisions, with no audio or network libraries, so they can be tested anywhere."""
from __future__ import annotations

import re
import sys
from collections import deque
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[2] / "backend"))
from app import wake  # noqa: E402 - the wake phrase rules are the backend's; that file needs only the standard library
from app.wake import after_wake, is_stop  # noqa: E402,F401


class Utterances:
    """Cut a stream of equal-length audio frames into utterances by loudness.

    The frames just before the first loud one are kept, because words begin softly ("hey"), and once someone is talking half
    the loudness counts as speech, because words end softly. Steady noise does not: it would keep "stop" waiting."""

    def __init__(self, threshold: float = 0.012, frame_s: float = 0.03, end_after_s: float = 0.9, max_s: float = 30.0) -> None:
        self.threshold = threshold
        self._before: deque = deque(maxlen=round(0.3 / frame_s))
        self._noise = 0.0                                  # how loud the room is when nobody talks
        self._quiet_end = round(end_after_s / frame_s)
        self._max = round(max_s / frame_s)
        self._min_voiced = round(0.2 / frame_s)            # shorter than this is a click or a cough
        self.reset()

    def reset(self) -> None:
        self._frames: list = []
        self._before.clear()
        self._voiced = self._quiet = 0

    def feed(self, frame, loudness: float) -> list | None:
        """The finished utterance's frames, or None while still listening."""
        softer = min(self.threshold, max(self.threshold / 2, self._noise * 2))
        loud = loudness >= (softer if self._frames else self.threshold)
        if not self._frames and not loud:
            self._before.append(frame)
            self._noise = self._noise * 0.95 + loudness * 0.05
            return None
        if not self._frames:
            self._frames = list(self._before)
        self._frames.append(frame)
        self._voiced += loud
        self._quiet = 0 if loud else self._quiet + 1
        if self._quiet < self._quiet_end and len(self._frames) < self._max:
            return None
        out = self._frames if self._voiced >= self._min_voiced else None
        self.reset()
        return out


# what speech-to-text invents from breath and room noise; none of them is a request
_PHANTOM = {"you", "thank you", "thanks", "thanks for watching", "thank you for watching", "bye", "bye bye", "so", "um", "uh", "hmm"}


def decide(heard: str, awake: bool, name: str = wake.DEFAULT, **called) -> tuple[str, str]:
    """(what to do, the command): "ignore", "listen" (the wake phrase alone), "stop" or "ask"."""
    if not words(heard):                                  # silence, or noise with no words in it
        return "ignore", ""
    command = after_wake(heard, name, **called)
    if command is None:
        if not awake:
            return ("stop", "") if is_stop(heard) else ("ignore", "")   # "stop" alone is always obeyed
        if " ".join(words(heard)) in _PHANTOM:
            return "ignore", ""
        command = heard.strip()
    if not command:
        return "listen", ""
    return ("stop", "") if is_stop(command) else ("ask", command)


def sentences(text: str, limit: int = 240) -> list[str]:
    """Split a reply so speech can start early and stop between pieces."""
    out: list[str] = []
    for part in re.split(r"(?<=[.!?।])\s+", (text or "").strip()):
        while len(part) > limit:
            cut = part.rfind(" ", 0, limit)
            cut = cut if cut > 0 else limit
            out.append(part[:cut])
            part = part[cut:].strip()
        if part:
            out.append(part)
    return out


def words(text: str) -> list[str]:
    return re.findall(r"\w+", (text or "").lower())


def is_echo(heard: str, saying: str) -> bool:
    """Is this just our own voice coming back through the microphone?"""
    said = words(heard)
    if not said:
        return True
    ours = set(words(saying))
    return sum(w in ours for w in said) / len(said) >= 0.8


def while_speaking(heard: str, saying: str, name: str = wake.DEFAULT, **called) -> tuple[str, str]:
    """What may interrupt a reply: only "stop" or a sentence that starts with the wake phrase. Anything else is noise or echo."""
    command = after_wake(heard, name, **called)
    if command is None:
        return ("stop", "") if is_stop(heard) and not is_echo(heard, saying) else ("ignore", "")
    if any(n.lower() in saying.lower() for n in (name, wake.OWN)) and is_echo(heard, saying) and not is_stop(command):
        return "ignore", ""                                # the reply itself says "Pilot, ..."
    if not command:
        return "listen", ""
    return ("stop", "") if is_stop(command) else ("ask", command)


def similarity(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    norm = (sum(x * x for x in a) * sum(y * y for y in b)) ** 0.5
    return dot / norm if norm else 0.0
