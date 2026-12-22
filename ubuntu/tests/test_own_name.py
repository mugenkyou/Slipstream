"""The names a user, a script or a safety rule relies on."""

import os

import pytest

from slipstream.audio.handsfree import VoiceRouter, is_stop
from slipstream.safety.gate import danger_reason
from slipstream.types import CompanionState
from slipstream.ubuntu.apps import RunningWindow, is_slipstream_window


@pytest.mark.parametrize("wake", ["Hey Slipstream", "Hey slip stream", "Hey, slip-stream", "OK Slipstream"])
def test_wake_phrase(wake):
    assert VoiceRouter().route(f"{wake}, open Firefox.") == ("command", "open Firefox.")
    assert is_stop(f"{wake}, stop")


@pytest.mark.parametrize("text", ["Slipstream is my project", "Hey, the stream is slow", "Hey, slippers on"])
def test_not_the_wake_phrase(text):
    assert VoiceRouter().route(text)[0] == "ignore"


@pytest.mark.parametrize("wm_class", ["slipstream-ubuntu", "Slipstream"])
def test_never_works_in_its_own_window(wm_class):
    assert is_slipstream_window(RunningWindow(1, os.getpid() + 1, "x", wm_class, "x"))


@pytest.mark.parametrize("command", ["slipstream", "python3 -m slipstream", "python3 -m slipstream.cli"])
def test_starting_itself_without_checks_is_dangerous(command):
    assert "safety checks disabled" in (danger_reason(f"{command} run --text x --no-confirm") or "")


def test_the_tray_shows_working_apart_from_idle(monkeypatch):
    QtWidgets = pytest.importorskip("PyQt5.QtWidgets")
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(["test"])
    from slipstream.gui.theme import STATE_COLORS, make_app_icon

    idle = make_app_icon().pixmap(64, 64).toImage()
    for state, colour in STATE_COLORS.items():
        if state != CompanionState.IDLE:
            assert make_app_icon(colour).pixmap(64, 64).toImage() != idle, state
    assert app
