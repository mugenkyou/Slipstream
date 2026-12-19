"""Pilot: the same risk rules as every other path, bounded, stoppable. Screen and model are fakes here;
`eval/pc_live.py` drives real Windows apps."""
import asyncio

import pytest

from app import risk
from app.config import settings
from app.pc import control, pilot, windows

E = risk.Element
NOTE = E(10, 10, "document", "Text editor", "Untitled - Notepad", focused=True)


def run(elements, moves, *, yes=None, more=False, after=None, stop_at=None, monkeypatch=None):
    done, asked, script = [], [], list(moves)
    screens = [elements]

    async def observe():
        now = after if after is not None and asked else screens[0]
        return windows.Snapshot(1, now[0].window if now else "", list(now))

    async def brain(system, user):
        return pilot.Moves(actions=script.pop(0) if len(script) > 1 else script[0])

    async def perform(a, snap):
        if stop_at == len(done):
            control.stop("test")
            control.check()
        done.append((a.action, a.n, a.text))
        return a.action

    async def authorize(c, args, **kw):
        if c.decision is risk.Decision.REFUSE:
            raise risk.Refused(c.reason)
        if c.decision is risk.Decision.APPROVE:
            asked.append((c.risk.value, kw["title"]))
            if not yes:
                raise risk.Refused("no", "rejected")
        return args

    async def again(goal, task_id, why):
        return more

    monkeypatch.setattr(risk, "authorize", authorize)
    monkeypatch.setattr(settings, "pilot_settle_s", 0)
    out = asyncio.run(pilot.run("goal", "task_p", observe=observe, brain=brain, perform=perform, more=again))
    return out, done, asked


A = pilot.Action
DONE = [A(action="done", text="ok")]


def test_ordinary_typing_needs_no_card(monkeypatch):
    out, done, asked = run([NOTE], [[A(action="type", n=0, text="milk")], DONE], monkeypatch=monkeypatch)
    assert out["status"] == "done" and done == [("type", 0, "milk")] and not asked


@pytest.mark.parametrize("element,action", [
    (E(1, 1, "button", "Send", "Chat"), A(action="click", n=0)),
    (E(1, 1, "button", "Delete", "Files"), A(action="click", n=0)),
    (E(1, 1, "button", "Buy now", "Shop"), A(action="click", n=0)),
    (E(1, 1, "button", "", "Chat"), A(action="click", n=0)),
    (E(1, 1, "edit", "Type a message", "Chat", focused=True), A(action="key", text="enter")),
    (E(1, 1, "edit", "Type a message", "Chat"), A(action="type", n=0, text="hi\n")),
    (NOTE, A(action="key", text="alt+f4")),
])
def test_a_risky_step_is_not_done_without_a_yes(monkeypatch, element, action):
    out, done, asked = run([element], [[action], DONE], yes=False, monkeypatch=monkeypatch)
    assert out["status"] == "declined" and asked and not done


@pytest.mark.parametrize("element,text", [(E(1, 1, "edit", "Password", "Bank", password=True), "hunter2"),
                                          (NOTE, "sk-proj-AbCdEf1234567890AbCdEf1234567890")])
def test_credentials_are_refused_even_if_the_user_would_say_yes(monkeypatch, element, text):
    out, done, asked = run([element], [[A(action="type", n=0, text=text)], DONE], yes=True, monkeypatch=monkeypatch)
    assert out["status"] == "declined" and not done and not asked


def test_nothing_happens_if_the_screen_changed_after_the_yes(monkeypatch):
    out, done, asked = run([E(1, 1, "button", "Send", "Chat")], [[A(action="click", n=0)], DONE], yes=True,
                           after=[E(1, 1, "button", "Delete account", "Chat")], monkeypatch=monkeypatch)
    assert asked and not done


def test_it_stops_at_the_budget_unless_the_user_allows_more(monkeypatch):
    out, done, _ = run([NOTE], [[A(action="scroll", text="down")]], monkeypatch=monkeypatch)
    assert out["status"] == "budget" and len(done) == settings.pilot_max_looks


def test_stop_ends_the_run_and_records_the_last_step(monkeypatch):
    out, done, _ = run([NOTE], [[A(action="scroll", text="down")]], stop_at=2, monkeypatch=monkeypatch)
    assert out["status"] == "stopped" and len(done) == 2 and out["last_action"] == "scroll" and not control.busy()


def test_moving_the_mouse_mid_click_stops_instead_of_clicking(monkeypatch):
    from app import screen_click
    pressed, position, moves = [], [0, 0], []

    class FakeUser32:
        def GetCursorPos(self, ref):
            ref._obj[0], ref._obj[1] = position

        def SetCursorPos(self, x, y):
            moves.append(1)
            position[0], position[1] = (x, y) if len(moves) != 5 else (x + 200, y)      # the user grabs the mouse

        def mouse_event(self, *a):
            pressed.append(a)

    class NoDpi:
        def __enter__(self): ...
        def __exit__(self, *a): ...

    monkeypatch.setattr(screen_click, "_u", FakeUser32(), raising=False)
    monkeypatch.setattr(screen_click, "_Physical", NoDpi)
    with pytest.raises(control.Stopped), control.drive():
        screen_click._glide_click(500, 500, dur=0.01)
    assert not pressed and not control.busy()
