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
