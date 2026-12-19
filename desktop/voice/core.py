"""The voice daemon's decisions, with no audio or network libraries, so they can be tested anywhere."""
from __future__ import annotations

import re

# how speech-to-text writes the name: "slip stream", "slipstreem", "sleep stream"
_WAKE = re.compile(r"^\W*(?:(?:hey|hi|hay|ok|okay|a)\W+)?(?:sl[ie]{1,2}p|slit)\W*str(?:ea|ee|i)m\b\W*", re.I)
_STOP = re.compile(r"^\W*(?:please\W+)?(?:stop|cancel|abort)(?:\W+(?:it|that|everything|now|please))*\W*$", re.I)


def after_wake(text: str) -> str | None:
    """What was said after "Hey Slipstream" ("" if only the name), or None when it was not addressed to us."""
    m = _WAKE.match(text or "")
    return None if m is None else text[m.end():].strip()


def is_stop(text: str) -> bool:
    return bool(_STOP.match(text or ""))


class Utterances:
    """Cut a stream of equal-length audio frames into utterances by loudness."""

    def __init__(self, threshold: float = 0.012, frame_s: float = 0.03, end_after_s: float = 0.8, max_s: float = 15.0) -> None:
        self.threshold = threshold
        self._quiet_end = round(end_after_s / frame_s)
        self._max = round(max_s / frame_s)
        self._min_voiced = round(0.25 / frame_s)           # shorter than this is a click or a cough
        self.reset()

    def reset(self) -> None:
        self._frames: list = []
        self._voiced = self._quiet = 0

    def feed(self, frame, loudness: float) -> list | None:
        """The finished utterance's frames, or None while still listening."""
        loud = loudness >= self.threshold
        if not self._frames and not loud:
            return None
        self._frames.append(frame)
        self._voiced += loud
        self._quiet = 0 if loud else self._quiet + 1
        if self._quiet < self._quiet_end and len(self._frames) < self._max:
            return None
        out = self._frames if self._voiced >= self._min_voiced else None
        self.reset()
        return out


def decide(heard: str, awake: bool) -> tuple[str, str]:
    """(what to do, the command): "ignore", "listen" (name only), "stop" or "ask"."""
    command = after_wake(heard)
    if command is None:
        if not awake:
            return ("stop", "") if is_stop(heard) else ("ignore", "")   # "stop" alone is always obeyed
        command = heard.strip()
    if not command:
        return "listen", ""
    return ("stop", "") if is_stop(command) else ("ask", command)
