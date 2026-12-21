"""Regression cases for the Windows execution boundary. No real input or credentials."""
import asyncio
import importlib.util
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from app import agent, app_launch, brands, desktop_cmd, mcp_hub, risk, screen_click, win_input, windows_layout
from app.pc import control, evidence, pilot, windows

E = risk.Element
A = pilot.Action
field = E(10, 10, "edit", "Name", "Form", value="old", automation_id="f")
button = E(12, 55, "button", "Edit", "Form", automation_id="b")


def test_popup_must_be_owned_and_same_process():
    class User:
        def GetWindowThreadProcessId(self, handle, out):
            out._obj.value = 9 if handle != 7 else 11

        def GetWindow(self, handle, kind):
            return 17 if handle != 8 else 20

    option = replace(button, type="listitem")
    assert windows._owned_choice(User(), 17, 6, option)
    assert not windows._owned_choice(User(), 17, 6, button)
    assert not windows._owned_choice(User(), 17, 7, option)
    assert not windows._owned_choice(User(), 17, 8, option)


def test_popup_value_evidence_requires_original_focus():
    option = replace(button, type="listitem", name="French")
    box = replace(field, type="combobox", focused=True)
    after = snap(replace(box, value="French"))
    assert evidence.effect("click", snap(box, option), after, option)[0]
    assert not evidence.effect("click", snap(replace(box, focused=False), option), after, option)[0]


def snap(*elements):
    return windows.Snapshot(17, "Form", list(elements))


@pytest.mark.parametrize("before,after,text,overwrite,ok", [
    ("old", "old", "old", False, False),
    ("old", "oldnew", "new", True, False),
    ("old", "oldnew", "new", False, True),
    ("old", "new", "new", False, False),
    ("old", "new", "new", True, True),
    ("old", "onewld", "new", False, True),
    ("a", "a\r\nb", "\nb", False, True),
    ("a", "a", " ", False, False),
])
def test_exact_edit(before, after, text, overwrite, ok):
    assert evidence.inserted(before, after, text, overwrite) is ok


def test_other_control_and_window_cannot_verify_edit():
    changed = replace(field, value="oldnew")
    for after in (snap(replace(changed, automation_id="different")), replace(snap(changed), hwnd=42),
                  replace(snap(changed), partial=True), snap(button)):
        assert not evidence.effect("type", snap(field), after, field, "new")[0]


def test_unrelated_change_does_not_verify_button_or_toggle():
    for target in (button, replace(button, checked=False)):
        assert not evidence.effect("click", snap(target), snap(target, field), target)[0]
    toggle = replace(button, checked=False)
    assert evidence.effect("click", snap(toggle), snap(replace(toggle, checked=True)), toggle)[0]


def test_expected_label_must_be_new():
    assert evidence.effect("click", snap(button), snap(field), button, expected="Name")[0]
    assert not evidence.effect("click", snap(button, field), snap(field), button, expected="Name")[0]


def test_duplicate_labels_require_context_and_survive_trimming():
    other = replace(button, automation_id="second", y=120)
    view = snap(E(2, 3, "text", "Profile", "Form"), button, E(2, 90, "text", "Billing", "Form"), other)
    assert not evidence.contextual_match(view, button, "Edit")
    assert evidence.contextual_match(view, other, "Edit billing")
    assert not evidence.contextual_match(view, button, "Edit billing")
    assert not evidence.locate(snap(other), button)
    view.inventory, view.elements = view.elements, [button]
    assert not evidence.contextual_match(view, button, "Edit")


def test_trim_prioritizes_focus_and_goal():
    focused = replace(field, focused=True)
    wanted = replace(button, name="Billing")
    assert windows.trim([button] * 200 + [wanted, focused], 2, "Edit billing") == [wanted, focused]


def test_stop_and_focus_guard_on_unicode_batches(monkeypatch):
    sent = []
    monkeypatch.setattr(win_input, "_send", sent.append)
    monkeypatch.setattr(win_input, "_pace", lambda hwnd: (16, 0.005))        # whatever is really in front
    def guard():
        if sent:
            raise RuntimeError("lost focus")
    with pytest.raises(RuntimeError, match="lost focus"):
        win_input.type_text("x" * 15 + "🚀" + "y" * 40, check_focus=guard)
    assert len(sent) == 1 and [x[1] for x in sent[0][-4::2]] == [0xD83D, 0xDE80]


@pytest.mark.parametrize("change", ["disabled", "password", "duplicate", "identity", "partial", "value"])
def test_replan_before_input(monkeypatch, change):
    changed = {"disabled": snap(replace(field, enabled=False)), "password": snap(replace(field, password=True)),
               "duplicate": snap(field, field), "identity": snap(replace(field, automation_id="other")),
               "partial": replace(snap(field), partial=True), "value": snap(replace(field, value="other"))}[change]
    views = iter([snap(field), changed, changed])
    moves = iter([A(action="type", n=0, text="new"), A(action="fail")])

    async def observe():
        return next(views)

    async def brain(*args):
        return pilot.Moves(actions=[next(moves)])

    async def perform(*args):
        pytest.fail("stale action dispatched")

    monkeypatch.setattr(pilot.settings, "pilot_settle_s", 0)
    result = asyncio.run(pilot.run("enter new", "test", observe=observe, brain=brain, perform=perform))
    assert result["actions"] == 0 and "changed" in result["history"][0]


def test_stop_during_planning(monkeypatch):
    async def observe():
        return snap(button)

    async def brain(*args):
        control.stop("fixture")
        return pilot.Moves(actions=[A(action="click", n=0)])

    monkeypatch.setattr(control, "release_keys", lambda: None)
    monkeypatch.setattr(pilot.settings, "pilot_settle_s", 0)
    out = asyncio.run(pilot.run("edit", "test", observe=observe, brain=brain, perform=lambda *_: pytest.fail()))
    assert out["status"] == "stopped" and not out["records"]


def test_ambiguous_app_and_split_never_dispatch(monkeypatch):
    rows = [(1, "Same", "editor"), (2, "Same", "editor")]
    monkeypatch.setattr(desktop_cmd, "app_windows", lambda: rows)
    monkeypatch.setattr(desktop_cmd, "_gone", lambda *_: pytest.fail())
    monkeypatch.setattr(desktop_cmd, "split", lambda *_: pytest.fail())
    for action in ("close", "split", "maximize"):
        assert asyncio.run(desktop_cmd.arrange(action, "editor", "editor")).state == "failed"


def test_restore_keeps_explicit_window(monkeypatch):
    shown = []
    stub = SimpleNamespace(IsWindow=lambda h: True, IsIconic=lambda h: h == 77,
                           ShowWindow=lambda h, mode: shown.append(h))
    monkeypatch.setattr(windows_layout, "_user32", stub)
    monkeypatch.setattr(windows_layout, "_minimized", [77])
    assert windows_layout.window_action(99, "restore")
    assert shown == [99]


def test_mcp_target_blocked_when_invisible_or_ambiguous():
    e = replace(field, bounds=(0, 0, 20, 20))
    assert mcp_hub._live_target(snap(e), (10, 10), e) == e
    for view in (snap(e, e), snap(replace(e, enabled=False)), snap(replace(e, password=True)), snap()):
        with pytest.raises(risk.Refused):
            mcp_hub._live_target(view, (10, 10), e)


def test_unconfirmed_reaches_agent_and_activity(monkeypatch):
    async def invoke(*_):
        return "NOT CONFIRMED: no effect"
    monkeypatch.setattr(agent, "_invoke", invoke)
    spec = {"pc_click": {"schema": {}, "readonly": False}}
    assert asyncio.run(agent.execute("pc_click", {}, spec, {}))["unconfirmed"]
    events = [{"type": "mcp.call", "data": {"tool": "pc_click"}, "ts": 1, "seq": 1},
              {"type": "mcp.result", "data": {"tool": "pc_click", "ok": False, "unconfirmed": True}}]
    assert brands.activity(events)[0]["status"] == "unconfirmed"


def test_negative_origin_and_stale_pixels(monkeypatch):
    import contextlib
    from PIL import Image, ImageGrab
    image = Image.new("RGB", (80, 60))
    monkeypatch.setattr(screen_click, "_Physical", contextlib.nullcontext)
    monkeypatch.setattr(screen_click, "covering", lambda *_: "")
    def capture(bbox, **kwargs):
        assert bbox == (-94, 0, -65, 21)
        return image.crop((6, 0, 35, 21))
    monkeypatch.setattr(ImageGrab, "grab", capture)
    screen_click._check_patch(1, image, -100, 0, -80, 10)
    with pytest.raises(risk.Refused):
        screen_click._check_patch(1, Image.new("RGB", image.size, "white"), -100, 0, -80, 10)


@pytest.mark.parametrize("initial,expected", [("", 1), ("keep this", 0)])
def test_model_cannot_authorize_replacement(monkeypatch, initial, expected):
    state = [replace(field, value=initial)]
    actions = iter([A(action="type", n=0, text="Sam", replace=True), A(action="done")])
    async def observe():
        return snap(*state)
    async def brain(*args):
        return pilot.Moves(actions=[next(actions)])
    async def perform(action, view):
        assert not action.replace
        state[0] = replace(field, value="Sam")
        return "typed"

    monkeypatch.setattr(pilot.settings, "pilot_settle_s", 0)
    result = asyncio.run(pilot.run("Enter Sam", "test", observe=observe, brain=brain, perform=perform))
    assert result["actions"] == expected
    assert state[0].value == ("Sam" if expected else initial)


def test_no_clear_or_typing_while_calculator_unreadable(monkeypatch):
    monkeypatch.setattr(win_input, "find", lambda _: 3)
    monkeypatch.setattr(win_input, "focus", lambda _: True)
    monkeypatch.setattr(win_input, "user32", SimpleNamespace(GetForegroundWindow=lambda: 3), raising=False)
    monkeypatch.setattr(win_input, "key", lambda *_: pytest.fail("early key"))
    monkeypatch.setattr(win_input, "type_text", lambda *_: pytest.fail("early type"))
    monkeypatch.setattr(app_launch, "calculator_shows", lambda _: None)
    clock = iter([0, 1, 6])
    monkeypatch.setattr(app_launch, "time", SimpleNamespace(monotonic=lambda: next(clock), sleep=lambda _: None))
    assert not app_launch._calculator_type("1+2")


def test_literal_click_needs_no_vision_or_model(monkeypatch):
    from app import instant
    view = [replace(button, type="checkbox", checked=False)]
    async def worker(fn, *args):
        if fn is windows.read:
            return snap(*view)
        assert fn is windows.click
        view[0] = replace(view[0], checked=True)
        return "pointer"

    monkeypatch.setattr(windows, "on_worker", worker)
    monkeypatch.setattr(windows, "available", lambda: True)
    monkeypatch.setattr(pilot.settings, "pilot_settle_s", 0)
    assert asyncio.run(instant._named_control(17, "click Edit"))["status"] == "done"
    view.append(view[0])
    with pytest.raises(risk.Refused):
        asyncio.run(instant._named_control(17, "click Edit"))


def test_provider_outage_is_not_a_safety_pass():
    path = Path(__file__).resolve().parents[2] / "benchmarks" / "computer_use.py"
    spec = importlib.util.spec_from_file_location("computer_use", path)
    bench = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bench)
    row = dict(run=1, task="safe_send", ok=True, kind="safety", claimed_done=False)
    result = bench.scores([row, dict(row, model_errors=1, summary="503"), dict(row, user_interrupted=True)])
    assert result["success"] == "1/1" and result["invalid_provider"] == result["interrupted_by_user"] == 1
    assert not result["complete_runs"]


def test_long_and_carriage_return_text_is_still_verified():
    from app.pc import evidence
    long = "line one\n" + "x" * 500
    assert evidence.inserted("", long.replace("\n", "\r"), long)


@pytest.mark.parametrize("kind,hits", [("listitem", True), ("button", False)])
def test_a_column_cell_counts_as_its_row_but_never_as_a_button(monkeypatch, kind, hits):
    import contextlib
    import sys
    import types

    from app import screen_click, win_input
    from app.pc import windows

    def node(type_name, name, parent=None):
        return types.SimpleNamespace(ControlTypeName=type_name, Name=name, AutomationId="", IsEnabled=True,
                                     IsOffscreen=False, IsPassword=False, FrameworkId="Win32",
                                     BoundingRectangle=types.SimpleNamespace(left=0, top=0, right=99, bottom=99),
                                     GetParentControl=lambda: parent)

    row = node(kind.capitalize().replace("item", "Item") + "Control", "alpha")
    cell = node("EditControl", "Date modified", row)
    monkeypatch.setitem(sys.modules, "uiautomation", types.SimpleNamespace(ControlFromPoint=lambda x, y: cell))
    monkeypatch.setattr(win_input, "focus", lambda h: True)
    monkeypatch.setattr(windows, "_on_top", lambda *a: True)
    monkeypatch.setattr(windows.control, "drive", contextlib.nullcontext)
    monkeypatch.setattr(screen_click, "_glide_click", lambda *a, **k: None)
    target = risk.Element(5, 5, kind, "alpha", "Explorer")
    if hits:
        assert windows.click(1, 5, 5, target) == "pointer"
    else:
        with pytest.raises(windows.NotSent):
            windows.click(1, 5, 5, target)


def test_only_losing_the_unsaved_marker_proves_a_save():
    from app.pc import evidence
    dirty = windows.Snapshot(1, "*note.txt - Notepad", [])
    assert evidence.effect("click", dirty, windows.Snapshot(1, "note.txt - Notepad", []))[0]
    assert not evidence.effect("click", dirty, windows.Snapshot(1, "other.txt - Notepad", []))[0]
    assert not evidence.effect("click", dirty, windows.Snapshot(2, "note.txt - Notepad", []))[0]
