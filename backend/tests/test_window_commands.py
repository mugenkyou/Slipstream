"""Commands about the window in front: routing, geometry across monitors, and honest failure."""
import asyncio

import pytest

from app import instant, windows_layout


@pytest.mark.parametrize("said,verb", [
    ("minimize this window", "minimize"), ("Minimise.", "minimize"), ("maximize the current window", "maximize"),
    ("restore the window", "restore"), ("switch to the previous window", "previous"),
    ("move this window to the left half", "left"), ("snap the window to the right", "right"),
    ("put it in the top left corner", "top left"), ("Hey Slipstream, move this window to the other monitor", "monitor"),
])
def test_window_phrases_are_instant(said, verb):
    assert instant.match(said)[1] == ("window", verb)


@pytest.mark.parametrize("said", ["move YouTube to the top right", "close this window", "minimize my expenses",
                                  "maximize this and open gmail", "move this file to the left folder"])
def test_named_closing_and_longer_requests_are_left_to_others(said):
    assert instant.match(said) is None


def test_regions_work_on_a_monitor_left_of_the_main_one():
    assert windows_layout.region_rect((-1920, 0, 0, 1040), "right") == (-960, 0, 960, 1040)
    assert windows_layout.region_rect((0, 0, 1920, 1040), "bottom right") == (960, 520, 960, 520)


def test_a_window_keeps_its_relative_place_on_the_other_monitor():
    assert windows_layout.carried_rect((960, 0, 960, 1040), (0, 0, 1920, 1040), (-1280, 0, 0, 720)) == (-640, 0, 640, 720)
    assert windows_layout.carried_rect((1800, 900, 800, 600), (0, 0, 1920, 1040), (-1920, 0, 0, 1040)) == (-800, 440, 800, 600)


def test_a_move_that_did_not_happen_is_not_reported_as_done(monkeypatch):
    monkeypatch.setattr(instant.sys, "platform", "win32")
    monkeypatch.setattr(instant, "target_window", lambda: (7, "Admin Console"))
    monkeypatch.setattr(instant, "run", lambda *a: False)
    assert asyncio.run(instant.try_handle("maximize this window")) == "I couldn't do that on Admin Console."
