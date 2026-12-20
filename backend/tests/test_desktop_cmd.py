"""Screen questions and window commands are recognised, and ordinary requests are left alone."""
import asyncio

import pytest

from app import desktop_cmd, instant, risk


@pytest.mark.parametrize("said", [
    "Look at my screen", "Look at my screen and tell me what's wrong.", "What am I looking at?", "Read what's on my screen",
    "What's written in this window?", "Can you see this error?", "Read this page", "What error is displayed?",
    "What is currently open?", "Describe what's visible on my screen", "Read the error in this window"])
def test_screen_questions_are_seen_as_such(said):
    assert desktop_cmd.wants_look(instant._norm(said))


@pytest.mark.parametrize("said", ["open YouTube", "click the play button on my screen", "read my email", "what is 2 plus 2",
                                  "move this window to the other screen"])
def test_other_requests_are_not_screen_questions(said):
    assert not desktop_cmd.wants_look(instant._norm(said))


@pytest.mark.parametrize("said,want", [
    ("Close all these windows", ("close_all", "", "")),
    ("close all chrome windows", ("close_all", "chrome", "")),
    ("Can you close Brave browser?", ("close", "brave browser", "")),
    ("Close edge.", ("close", "edge", "")),
    ("close this window", ("close", "", "")),
    ("Put Chrome on the left and VS Code on the right", ("split", "chrome", "vs code")),
    ("put notepad on the right and edge on the left", ("split", "edge", "notepad")),
    ("Split the screen between Chrome and Notepad", ("split", "chrome", "notepad")),
    ("split these two windows", ("split", "", "")),
    ("minimise Chrome", ("minimize", "chrome", "")),
    ("close the tab", None), ("put milk and eggs on my list", None), ("minimize this window", None), ("open edge", None)])
def test_window_commands(said, want):
    assert desktop_cmd.parse(instant._norm(said)) == want


WINDOWS = [(1, "Inbox - Google Chrome", "chrome"), (2, "a.py - line - Visual Studio Code", "code"),
           (3, "New tab - Microsoft Edge", "msedge"), (4, "Untitled - Notepad", "notepad")]


@pytest.mark.parametrize("name,ids", [("edge", [3]), ("the browser", [1]), ("vs code", [2]), ("notepad", [4]), ("spotify", [])])
def test_names_find_their_window(name, ids):
    assert [w[0] for w in desktop_cmd.matching(name, WINDOWS)] == ids


def test_closing_everything_needs_a_yes(monkeypatch):
    async def no(*a, **kw):
        raise risk.Refused("Not closed.")

    monkeypatch.setattr(risk, "authorize", no)
    monkeypatch.setattr(desktop_cmd, "_gone", lambda hwnds, wait=3: pytest.fail("closed without a yes"))
    assert asyncio.run(desktop_cmd.close(WINDOWS, ask=True)) == "Not closed."


def test_a_window_that_stays_open_is_reported(monkeypatch):
    monkeypatch.setattr(desktop_cmd, "_gone", lambda hwnds, wait=3: [4])
    assert "Still open: Untitled - Notepad" in asyncio.run(desktop_cmd.close(WINDOWS[-1:], ask=False))


def test_no_picture_means_no_description(monkeypatch):
    def broken(hwnd):
        raise OSError("no screen")

    monkeypatch.setattr(desktop_cmd.llm, "for_screen", lambda: [object()])
    monkeypatch.setattr(desktop_cmd, "_grab", broken)
    monkeypatch.setattr(instant, "target_window", lambda: (0, ""))
    assert "haven't seen it" in asyncio.run(desktop_cmd.look("look at my screen"))


def test_press_reaches_the_screen_but_keys_do_not():
    assert instant.screen_request("Press save") and instant.screen_request("Press the Save report button")
    assert not instant.screen_request("press enter") and not instant.screen_request("press control c")


@pytest.mark.parametrize("over,pictures,clicked,changed", [
    ("Task Manager", [b"a", b"a"], 0, None),      # covered: no click at all
    ("", [b"a", b"a"], 1, False),                 # clicked, nothing changed: never reported as done
    ("", [b"a", b"b"], 1, True)])
def test_a_click_is_only_believed_when_the_spot_changed(monkeypatch, over, pictures, clicked, changed):
    from app import screen_click
    clicks = []
    monkeypatch.setattr(screen_click, "_judge", lambda what, words: risk.Classification("click", risk.Risk.READ, "test"))
    monkeypatch.setattr(screen_click, "covering", lambda hwnd, x, y: over)
    monkeypatch.setattr(screen_click, "_seen", lambda hwnd, x, y: pictures.pop(0))
    monkeypatch.setattr(screen_click, "_glide_click", lambda x, y: clicks.append((x, y)))
    monkeypatch.setattr(screen_click, "_u", object(), raising=False)
    monkeypatch.setattr(screen_click, "_Physical", __import__("contextlib").nullcontext)
    screen_click.last_changed = None
    job = screen_click._gated_click(10, 10, "Save", "press save", None, 1)
    if over:
        with pytest.raises(risk.Refused, match="covering"):
            asyncio.run(job)
    else:
        asyncio.run(job)
    assert len(clicks) == clicked and screen_click.last_changed is changed


def test_closing_an_app_with_several_windows_asks(monkeypatch):
    asked = []

    async def close(found, *, ask):
        asked.append(ask)
        return "ok"

    monkeypatch.setattr(desktop_cmd, "close", close)
    for windows in ([(1, "a - Google Chrome", "chrome")], [(1, "a", "chrome"), (2, "b", "chrome")]):
        monkeypatch.setattr(desktop_cmd, "app_windows", lambda: windows)
        asyncio.run(desktop_cmd.arrange("close", "chrome"))
    assert asked == [False, True]
