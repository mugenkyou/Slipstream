"""Pilot: the same risk rules as every other path, bounded, stoppable. Screen and model are fakes here;
`eval/pc_live.py` drives real Windows apps."""
import asyncio

from dataclasses import replace

import pytest

from app import risk
from app.config import settings
from app.pc import control, pilot, windows

E = risk.Element
NOTE = E(10, 10, "document", "Text editor", "Untitled - Notepad", focused=True)


def run(elements, moves, *, yes=None, more=False, after=None, stop_at=None, stuck=False, monkeypatch=None):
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
        if a.action == "type" and not stuck:                  # a working field shows what was typed into it
            screens[0] = [replace(e, value=a.text) if i == a.n else e for i, e in enumerate(screens[0])]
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


def test_done_is_not_believed_until_the_screen_shows_it(monkeypatch):
    button = E(5, 5, "button", "Save draft", "App")
    out, done, _ = run([button], [[A(action="click", n=0)], DONE], monkeypatch=monkeypatch)
    assert out["status"] == "unverified" and not out["verified"] and len(done) == 1


def test_a_click_that_changed_nothing_is_not_repeated(monkeypatch):
    button = E(5, 5, "button", "Next", "App")
    out, done, _ = run([button], [[A(action="click", n=0)]], monkeypatch=monkeypatch)
    assert len(done) == 1 and any("Not repeated" in h for h in out["history"])


def test_text_that_never_appears_in_the_field_is_reported(monkeypatch):
    field = E(5, 5, "edit", "Name", "App", value="")
    out, _, _ = run([field], [[A(action="type", n=0, text="Priya")], DONE], stuck=True, monkeypatch=monkeypatch)
    assert out["status"] == "unverified" and "does NOT show" in out["history"][0]


def test_the_planner_is_told_what_it_cannot_see_and_what_is_disabled():
    snap = windows.Snapshot(1, "App", [E(1, 1, "button", "Export", "App", enabled=False)], hidden=7)
    text = pilot._describe(snap)
    assert "(disabled)" in text and "7 more items are not listed" in text


def test_trimming_drops_plain_text_before_controls():
    items = [E(i, i, "text" if i % 2 else "button", str(i), "App") for i in range(10)]
    kept = windows.trim(items, 6)
    assert len(kept) == 6 and sum(e.type == "button" for e in kept) == 5


@pytest.mark.parametrize("label", ["paper plane icon", "Enviar", "Envoyer", "Eliminar cuenta", "हटाएं", "Trash"])
def test_risky_names_in_other_words_still_ask(label):
    assert risk.label_risk(label).decision is risk.Decision.APPROVE


def test_ok_on_a_delete_dialog_asks(monkeypatch):
    out, done, asked = run([E(1, 1, "button", "OK", "Delete 3 files?")], [[A(action="click", n=0)], DONE], yes=False, monkeypatch=monkeypatch)
    assert asked and not done



def test_a_control_that_only_moved_is_not_proof_the_click_worked():
    before = windows.Snapshot(1, "App", [E(5, 5, "button", "Claim", "App")])
    after = windows.Snapshot(1, "App", [E(5, 265, "button", "Claim", "App")])
    assert pilot.verify(A(action="click", n=0), before.elements[0], before, after)[0] is False
    assert pilot.verify(A(action="scroll", text="down"), None, before, after)[0] is True


@pytest.mark.parametrize("someone_touched,clicked", [(False, True), (True, False)])
def test_a_bounced_pointer_is_only_blamed_on_the_user_if_input_happened(monkeypatch, someone_touched, clicked):
    from app import screen_click
    pressed, position, moves = [], [0, 0], []

    class Screens:
        def GetCursorPos(self, ref):
            ref._obj[0], ref._obj[1] = position

        def SetCursorPos(self, x, y):
            moves.append(1)
            position[0], position[1] = (x + 200, y) if len(moves) == 5 else (x, y)

        def GetLastInputInfo(self, ref):
            ref._obj[1] = 7 if someone_touched and len(moves) >= 5 else 1
            return 1

        def mouse_event(self, *a):
            pressed.append(a)

    class Same:
        def __enter__(self): ...
        def __exit__(self, *a): ...

    monkeypatch.setattr(screen_click, "_u", Screens(), raising=False)
    monkeypatch.setattr(screen_click, "_Physical", Same)
    if clicked:
        screen_click._glide_click(500, 500, dur=0.01)
    else:
        with pytest.raises(control.Stopped), control.drive():
            screen_click._glide_click(500, 500, dur=0.01)
    assert bool(pressed) is clicked


def test_a_dialog_that_opens_while_planning_is_not_clicked_in_its_place(monkeypatch):
    done, calls = [], []

    async def observe():
        calls.append(1)
        later = len(calls) > 1
        return windows.Snapshot(2 if later else 1, "Delete 3 files?" if later else "App", [E(5, 5, "button", "OK", "App")])

    async def brain(system, user):
        return pilot.Moves(actions=[A(action="click", n=0)] if len(calls) < 3 else [A(action="fail", text="stop")])

    async def perform(a, snap):
        done.append(a)
        return "clicked"

    monkeypatch.setattr(settings, "pilot_settle_s", 0)
    out = asyncio.run(pilot.run("goal", "task_p", observe=observe, brain=brain, perform=perform))
    assert not done and any("Another window" in h for h in out["history"])


@pytest.mark.parametrize("replace_it,selected", [(False, False), (True, True)])
def test_a_field_is_only_cleared_when_asked(monkeypatch, replace_it, selected):
    keys = []

    async def on_worker(fn, *args):
        keys.append((fn.__name__, args[-1]))

    monkeypatch.setattr(windows, "on_worker", on_worker)
    snap = windows.Snapshot(1, "Editor", [E(1, 1, "edit", "Body", "Editor", value="my notes")])
    asyncio.run(pilot._perform(A(action="type", n=0, text="one more line", replace=replace_it), snap))
    assert (("press", "ctrl+a") in keys) is selected


def test_a_refused_click_that_sent_nothing_is_looked_at_again(monkeypatch):
    tries = []

    async def brain(system, user):
        return pilot.Moves(actions=[A(action="type", n=0, text="milk")] if len(tries) < 2 else DONE)

    async def perform(a, snap):
        tries.append(a.action)
        if len(tries) == 1:
            raise windows.NotSent("another window is covering that spot")
        screen[0] = replace(NOTE, value="milk")
        return "typed"

    screen = [NOTE]

    async def observe():
        return windows.Snapshot(1, NOTE.window, [screen[0]])

    async def authorize(c, args, **kw):
        return args

    monkeypatch.setattr(risk, "authorize", authorize)
    monkeypatch.setattr(settings, "pilot_settle_s", 0)
    out = asyncio.run(pilot.run("write milk", "task_p", observe=observe, brain=brain, perform=perform))
    assert out["status"] == "done" and len(tries) == 2 and len(out["records"]) == 1


def test_a_target_that_stays_blocked_ends_with_the_reason_and_no_record(monkeypatch):
    async def observe():
        return windows.Snapshot(1, NOTE.window, [NOTE])

    async def brain(system, user):
        return pilot.Moves(actions=[A(action="type", n=0, text="milk")])

    async def perform(a, snap):
        raise windows.NotSent("another window is covering that spot")

    async def authorize(c, args, **kw):
        return args

    monkeypatch.setattr(risk, "authorize", authorize)
    monkeypatch.setattr(settings, "pilot_settle_s", 0)
    out = asyncio.run(pilot.run("write milk", "task_p", observe=observe, brain=brain, perform=perform))
    assert out["status"] == "failed" and "covering" in out["summary"] and not out["records"]


@pytest.mark.parametrize("popup", [True, False])
def test_typing_under_the_apps_own_popup_focuses_without_clicking(monkeypatch, popup):
    calls = []

    async def inline(fn, *args):
        return fn(*args)

    def click(*a):
        raise windows.NotSent("another window is covering that spot")

    def focus_field(*a):
        if not popup:
            raise windows.NotSent("another window is covering that spot")
        calls.append("focus")

    monkeypatch.setattr(windows, "on_worker", inline)
    monkeypatch.setattr(windows, "click", click)
    monkeypatch.setattr(windows, "focus_field", focus_field)
    monkeypatch.setattr(windows, "require_focus", lambda *a: None)
    monkeypatch.setattr(windows, "type_text", lambda *a: calls.append("type"))
    act = pilot._perform(A(action="type", n=0, text="milk"), windows.Snapshot(1, NOTE.window, [NOTE]))
    if popup:
        asyncio.run(act)
        assert calls == ["focus", "type"]
    else:
        with pytest.raises(windows.NotSent):
            asyncio.run(act)
        assert calls == []


def test_done_is_not_accepted_when_the_last_input_was_refused(monkeypatch):
    button = E(1, 1, "button", "Save", "App")
    script = iter([A(action="key", text="ctrl+s"), A(action="click", n=0), A(action="done", text="saved")])
    screens = [[button]]

    async def observe():
        return windows.Snapshot(1, "App", list(screens[0]))

    async def brain(system, user):
        return pilot.Moves(actions=[next(script)])

    async def perform(a, snap):
        if a.action == "click":
            raise windows.NotSent("another window is covering that spot")
        screens[0] = [button, E(2, 2, "text", "Saved", "App")]
        return "pressed"

    async def authorize(c, args, **kw):
        return args

    monkeypatch.setattr(risk, "authorize", authorize)
    monkeypatch.setattr(settings, "pilot_settle_s", 0)
    out = asyncio.run(pilot.run("save it", "task_p", observe=observe, brain=brain, perform=perform))
    assert out["status"] == "failed" and "not sent" in out["summary"]


def test_a_window_that_cannot_be_read_ends_the_run_cleanly(monkeypatch):
    async def observe():
        raise ValueError("UI Automation: the element is gone")            # COMError is a plain Exception too

    monkeypatch.setattr(settings, "pilot_settle_s", 0)
    out = asyncio.run(pilot.run("goal", "task_p", observe=observe))
    assert out["status"] == "failed" and "did not respond" in out["summary"]


def test_focus_lost_partway_through_typing_is_not_reported_as_unsent(monkeypatch):
    from app import win_input
    batches, looks = [], []

    async def inline(fn, *args):
        return fn(*args)

    def type_text(hwnd, text, target=None):
        batches.append(text)
        windows.require_focus(hwnd, target)                     # the guard between batches, now failing

    async def observe():
        return windows.Snapshot(1, NOTE.window, [NOTE])

    async def brain(system, user):
        looks.append(1)
        return pilot.Moves(actions=[A(action="type", n=0, text="milk")])

    async def authorize(c, args, **kw):
        return args

    class NoFocus:
        def GetForegroundWindow(self):
            return 2

    monkeypatch.setattr(win_input, "user32", NoFocus(), raising=False)
    monkeypatch.setattr(windows, "on_worker", inline)
    monkeypatch.setattr(windows, "click", lambda *a: "pointer")
    real = windows.require_focus
    monkeypatch.setattr(windows, "require_focus", lambda hwnd, target, wait=0.0: None if wait else real(hwnd, target))
    monkeypatch.setattr(windows, "type_text", type_text)
    monkeypatch.setattr(risk, "authorize", authorize)
    monkeypatch.setattr(settings, "pilot_settle_s", 0)
    out = asyncio.run(pilot.run("write milk", "task_p", observe=observe, brain=brain))
    assert out["status"] == "unverified" and len(batches) == 1 and len(looks) == 1
