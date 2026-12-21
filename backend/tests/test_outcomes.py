"""One meaning of success: done, failed or unconfirmed, whichever path acted; and input only goes where it was meant to."""
import asyncio
import re
import sys

import pytest

from app import app_launch, chain, db, multi, timeline, win_input
from app.events import current_task


def outcome_of(*steps):
    task = db.new_id("task")
    token = current_task.set(task)
    try:
        for tool, ok, unsure in steps:
            chain._step(tool, {"n": db.new_id("x")})(ok, unconfirmed=unsure)
    finally:
        current_task.reset(token)
    return timeline.outcome(task)


@pytest.mark.parametrize("steps,want", [
    ([("window", True, False)], "completed"),
    ([("window", True, True)], "unconfirmed"),
    ([("window", False, False)], "failed"),
    ([("window", True, False), ("screen_click", True, True)], "unconfirmed"),
    ([("model_wait", True, False), ("window", False, False)], "failed")])
def test_the_worst_step_decides_the_outcome(steps, want):
    assert outcome_of(*steps) == want


class Keyboard:
    def __init__(self, fronts):
        self.fronts, self.sent = fronts, 0

    def GetForegroundWindow(self):
        return self.fronts.pop(0) if len(self.fronts) > 1 else self.fronts[0]


def test_typing_stops_when_another_window_takes_the_focus(monkeypatch):
    sent = []
    monkeypatch.setattr(win_input, "user32", Keyboard([7, 99]), raising=False)
    monkeypatch.setattr(win_input, "_pace", lambda hwnd: (16, 0.005))
    monkeypatch.setattr(win_input, "_send", sent.append)
    with pytest.raises(RuntimeError, match="after 16 of 40"):
        win_input.type_text("x" * 40, 7)
    assert len(sent) == 1


@pytest.mark.skipif(sys.platform != "win32", reason="Calculator is a Windows app")
@pytest.mark.parametrize("typed,shown,says", [
    (True, "4", "4. It's on the calculator."),
    (True, "0.0105", "shows 0.0105 and not 4"),
    (True, None, "couldn't read its display"),
    (False, None, "didn't let me type")])
def test_a_sum_is_only_reported_as_the_display_shows_it(monkeypatch, typed, shown, says):
    monkeypatch.setattr(app_launch, "available", lambda: True)
    monkeypatch.setattr(app_launch, "calculator_type", lambda e: typed)
    monkeypatch.setattr(app_launch, "calculator_shows", lambda: shown)
    assert says in asyncio.run(app_launch.try_handle("open calculator and search 2 plus 2", "desktop"))


@pytest.mark.parametrize("url,sends", [("https://openrouter.ai/api/v1", True),
                                       ("https://generativelanguage.googleapis.com/v1beta/openai/", False)])
def test_the_openrouter_field_goes_only_to_openrouter_and_a_failure_is_not_fatal(monkeypatch, url, sends):
    seen = {}

    class Provider:
        base_url, _fast, name = url, "m", "compat"

        def _get(self):
            async def create(**kw):
                seen.update(kw)
                raise RuntimeError("400")
            return type("C", (), {"chat": type("X", (), {"completions": type("Y", (), {"create": staticmethod(create)})})})

    from app import agent
    monkeypatch.setattr(agent, "_provider", lambda: Provider())
    assert asyncio.run(multi.split("open calculator and search 2 plus 2")) == []
    assert bool(seen["extra_body"]) is sends


@pytest.mark.parametrize("after,confirmed", [("changed", True), ("same", False), (None, False)])
def test_a_windows_mcp_click_needs_the_window_to_change(monkeypatch, after, confirmed):
    from app import mcp_hub

    async def send(*a):
        return True, "did Click"

    async def gate(server, real, name, args):
        return args

    looks = iter(["same", after])

    async def controls():
        return next(looks)

    monkeypatch.setitem(mcp_hub._tools, "pc_click", (mcp_hub.PC_SERVER, "Click", None))
    for name, fake in (("_send", send), ("_gate", gate), ("_controls", controls), ("_remember_screen", lambda *a: None)):
        monkeypatch.setattr(mcp_hub, name, fake)
    reply = asyncio.run(mcp_hub.call("pc_click", {}))
    assert ("NOT CONFIRMED" not in reply) is confirmed


def test_typed_keys_are_stamped_as_ours(monkeypatch):
    """The "Esc twice" stop ignores these, so clearing Calculator can never stop the assistant itself."""
    stamps = []

    class User32:
        def SendInput(self, n, array, size):
            stamps.extend(array[i].u.ki.dwExtraInfo for i in range(n))

    monkeypatch.setattr(win_input, "user32", User32(), raising=False)
    win_input.key("esc")
    assert stamps == [win_input.OURS] * 2
