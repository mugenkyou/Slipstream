"""One input owner: no interleaving, Stop cuts off, and the fast paths are judged like every other action."""
import asyncio
import threading
import time

import pytest

from app import instant, mcp_tools, origin_guard, risk, screen_click, windows_layout
from app.pc import control


def test_android_floating_head_is_not_refused_but_lookalikes_are():
    assert origin_guard.allowed("https://appassets.androidplatform.net", "192.168.1.5:8080")
    for bad in ("https://appassets.androidplatform.net.evil.test", "http://appassets.androidplatform.net", "null"):
        assert not origin_guard.allowed(bad, "192.168.1.5:8080")


def test_two_owners_never_interleave():
    order = []

    def slow():
        with control.drive():
            order.append("a-in")
            time.sleep(0.1)
            order.append("a-out")

    async def go():
        t = threading.Thread(target=slow)
        t.start()
        await asyncio.sleep(0.02)
        async with control.adrive():
            order.append("b")
        t.join()

    asyncio.run(go())
    assert order == ["a-in", "a-out", "b"]


def test_stop_cuts_off_the_running_action_quickly():
    sent, stopped_at = [], []

    def typing():
        try:
            with control.drive():
                while True:
                    control.check()
                    sent.append(time.perf_counter())
                    time.sleep(0.01)
        except control.Stopped:
            stopped_at.append(time.perf_counter())

    t = threading.Thread(target=typing)
    t.start()
    time.sleep(0.05)
    pressed = time.perf_counter()
    control.stop("test")
    t.join(2)
    assert stopped_at and stopped_at[0] - pressed < 0.3 and not control.busy()
    with control.drive():
        control.check()                      # a new command afterwards works


def test_a_task_that_began_before_stop_cannot_start_typing():
    began = control.epoch()
    control.stop("test")
    with pytest.raises(control.Stopped):
        with control.drive(since=began):
            pass
    assert not control.busy()


@pytest.mark.parametrize("what,words", [("Send", "click that"), ("Buy now", "play the first one"), ("", "click this"),
                                        ("OK", "click delete")])
def test_a_screen_click_that_could_act_waits_for_a_yes(monkeypatch, what, words):
    clicked, asked = [], []

    async def no(c, args, **kw):
        asked.append(c.risk)
        raise risk.Refused("no", "rejected")

    monkeypatch.setattr(risk, "authorize", no)
    monkeypatch.setattr(screen_click, "_glide_click", lambda x, y: clicked.append((x, y)))
    with pytest.raises(risk.Refused):
        asyncio.run(screen_click._gated_click(5, 5, what, words, lambda: None))
    assert asked and not clicked


def test_an_ordinary_screen_click_needs_no_card(monkeypatch):
    clicked = []
    monkeypatch.setattr(screen_click, "_glide_click", lambda x, y: clicked.append((x, y)))
    asyncio.run(screen_click._gated_click(5, 6, "Kotlin in 100 seconds", "play the first video", lambda: None))
    assert clicked == [(5, 6)]


def test_a_secret_is_never_typed_by_the_instant_path(monkeypatch):
    typed = []
    monkeypatch.setattr(windows_layout, "find_by_title", lambda *a: 1)
    monkeypatch.setattr("app.win_input.type_text", typed.append)
    monkeypatch.setattr("app.win_input.title", lambda hwnd: "Untitled - Notepad")     # no real window: also runs on Linux
    out = asyncio.run(instant._type_into("type sk-proj-AbCdEf1234567890AbCdEf1234567890 in notepad"))
    assert "won't type" in out and not typed
    assert windows_layout.navigate(1, "https://x.test/?key=sk-proj-AbCdEf1234567890AbCdEf1234567890") is False


@pytest.mark.parametrize("payload,needs", [({"risk_class": "outbound"}, True), ({"risk_class": "financial"}, True),
                                           ({"risk_class": "destructive"}, True), ({}, True),
                                           ('{"risk_class": "state_change"}', False)])
def test_only_low_risk_cards_can_be_approved_by_voice(payload, needs):
    assert mcp_tools._needs_tap({"payload": payload}) is needs


def test_screenshots_go_to_the_cloud_only_when_allowed(monkeypatch):
    from types import SimpleNamespace

    from app.llm import llm
    cloud, local = SimpleNamespace(name="openai"), SimpleNamespace(name="ollama")
    monkeypatch.setattr(llm, "usable", lambda: [cloud, local])
    monkeypatch.setattr(screen_click.llm.for_screen.__globals__["settings"], "ollama_vision_model", "")
    monkeypatch.setattr(screen_click.llm.for_screen.__globals__["settings"], "vision_cloud", False)
    assert llm.for_screen() == [] and not screen_click.can_look()
    monkeypatch.setattr(screen_click.llm.for_screen.__globals__["settings"], "ollama_vision_model", "eyes")
    assert llm.for_screen() == [local]
    monkeypatch.setattr(screen_click.llm.for_screen.__globals__["settings"], "vision_cloud", True)
    assert llm.for_screen() == [local, cloud]
    from app import ui_prefs
    try:
        ui_prefs.save({"screen_reading": "off"})                               # the switch wins over .env, both ways
        assert llm.for_screen() == [local]
        ui_prefs.save({"screen_reading": "on"})
        monkeypatch.setattr(ui_prefs.settings, "vision_cloud", False)
        assert llm.for_screen() == [local, cloud]
    finally:
        ui_prefs.save({"screen_reading": ""})


def test_a_look_that_cannot_happen_says_which_part_is_missing(monkeypatch):
    from app import desktop_cmd, ui_prefs
    monkeypatch.setattr(desktop_cmd.llm, "usable", lambda: [])
    monkeypatch.setattr(desktop_cmd.llm, "active", lambda: [])
    try:
        ui_prefs.save({"screen_reading": "off"})
        assert "Allow screen reading" in asyncio.run(desktop_cmd.look("what is this"))
        ui_prefs.save({"screen_reading": "on"})
        assert "no AI service is connected" in asyncio.run(desktop_cmd.look("what is this"))
        monkeypatch.setattr(desktop_cmd.llm, "active", lambda: ["compat"])
        assert "failed several times" in asyncio.run(desktop_cmd.look("what is this"))
    finally:
        ui_prefs.save({"screen_reading": ""})


@pytest.mark.parametrize("window_class,sizes", [("Notepad", [1] * 40), ("Chrome_WidgetWin_1", [16, 16, 8])])
def test_apps_that_read_keys_late_get_one_character_at_a_time(monkeypatch, window_class, sizes):
    from app import win_input

    class User:
        def GetClassNameW(self, hwnd, buf, n):
            buf.value = window_class

        def GetForegroundWindow(self):
            return 7

    sent = []
    monkeypatch.setattr(win_input, "user32", User(), raising=False)
    monkeypatch.setattr(win_input, "_send", lambda events: sent.append(len(events) // 2))
    monkeypatch.setattr(win_input.time, "sleep", lambda s: None)
    win_input.type_text("a" * 40, 7)
    assert sent == sizes
