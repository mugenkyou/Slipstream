"""The assistant's state is one value that every desktop surface follows; its artwork is all present."""
import sys
import time
from pathlib import Path

import pytest

DESKTOP = Path(__file__).resolve().parents[2] / "desktop"
sys.path.insert(0, str(DESKTOP))

import brand  # noqa: E402


def test_every_state_reaches_every_surface_and_done_falls_back_to_idle(monkeypatch):
    monkeypatch.setattr(brand, "DONE_SECONDS", 0.05)
    hub, tray, cursor = brand.AssistantState(), [], []

    def broken(state):
        raise OSError("surface gone")

    hub.listeners += [broken, tray.append, cursor.append]
    for state in brand.STATES:
        assert hub.set(state)
    assert tray == cursor == list(brand.STATES)
    time.sleep(0.3)
    assert hub.state == "idle" and tray[-1] == "idle"
    assert not hub.set("speaking") and hub.state == "idle"


def test_a_newer_state_cancels_the_return_to_idle(monkeypatch):
    monkeypatch.setattr(brand, "DONE_SECONDS", 0.05)
    hub = brand.AssistantState()
    hub.set("done")
    hub.set("working")
    time.sleep(0.3)
    assert hub.state == "working"


def test_every_state_has_its_artwork():
    for state in brand.STATES:
        assert (brand.ASSETS / "tray" / f"tray-{state}.ico").is_file()
        assert (brand.ASSETS / "cursors" / brand.CURSORS[state]).is_file()
        for size in (128, 256):
            assert (brand.ASSETS / "avatar" / f"avatar-{state}-{size}.png").is_file()


def test_desktop_settings_are_off_until_switched_on():
    from app import slipstream
    assert slipstream.desktop_settings() == {"cursor_everywhere": False, "companion": False}
    slipstream.set_flag("companion", True)
    assert slipstream.desktop_settings() == {"cursor_everywhere": False, "companion": True}
    slipstream.set_flag("companion", False)


@pytest.mark.skipif(sys.platform != "win32", reason="Windows cursor loader")
def test_windows_can_load_every_cursor():
    """The brand kit's .ani files were rejected by Windows with a 128 px image in every frame."""
    for name in set(brand.CURSORS.values()):
        assert brand._load(name), name
