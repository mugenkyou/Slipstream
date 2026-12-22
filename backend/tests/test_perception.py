"""The blue light: on exactly while a picture of the screen is taken or read, whatever way that ends."""
import asyncio
import contextlib

import pytest
from PIL import Image

from app import desktop_cmd, mcp_hub, perception, screen_click
from app.events import bus


@pytest.fixture
def changes(monkeypatch):
    seen = []
    monkeypatch.setattr(bus, "publish", lambda kind, data, **k: seen.append(data["active"]) if kind == "perception.changed" else None)
    assert not perception.active()
    yield seen
    assert not perception.active()


@pytest.mark.parametrize("error", [None, RuntimeError, asyncio.CancelledError])
def test_on_from_the_picture_to_the_end_of_the_analysis(monkeypatch, changes, error):
    lit = []

    async def model(*a, **k):
        lit.append(perception.active())
        if error:
            raise error()
        return None

    @perception.looking()
    def grab(hwnd):
        lit.append(perception.active())
        return Image.new("RGB", (40, 40)), (0, 0), None
    monkeypatch.setattr(screen_click, "can_look", lambda: True)
    monkeypatch.setattr(screen_click, "_ask", model)
    monkeypatch.setattr(screen_click, "_grab", grab)
    with contextlib.suppress(Exception, asyncio.CancelledError):
        asyncio.run(screen_click.locate(1, "the button"))
    assert lit == [True, True] and changes == [True, False]


def test_overlapping_looks_end_with_the_last_one(changes):
    async def look(seconds):
        with perception.looking():
            await asyncio.sleep(seconds)

    async def go():
        short, long = asyncio.create_task(look(0.01)), asyncio.create_task(look(0.2))
        await short
        assert perception.active() and changes == [True]
        long.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await long
    asyncio.run(go())
    assert changes == [True, False]


def test_it_is_announced_from_a_worker_thread_and_never_stored():
    from app import db

    async def go():
        q = bus.subscribe()
        await asyncio.to_thread(perception.looking()(lambda: None))
        return [(await asyncio.wait_for(q.get(), 2))["data"]["active"] for _ in range(2)]
    assert asyncio.run(go()) == [True, False]
    assert db.query("SELECT count(*) n FROM events WHERE type = 'perception.changed'")[0]["n"] == 0


def test_a_failed_announcement_does_not_leave_it_on(monkeypatch):
    def broken(*a, **k):
        raise RuntimeError("bus is down")
    monkeypatch.setattr(bus, "publish", broken)
    with perception.looking():
        assert perception.state()["active"]
    assert not perception.active()


@pytest.mark.parametrize("tool,args,expected", [
    ("Screenshot", {}, True), ("Snapshot", {"use_vision": True}, True), ("Snapshot", {"save_path": "C:/x.png"}, True),
    ("Snapshot", {}, False), ("Snapshot", {"use_vision": "false"}, False), ("Type", {"text": "hi"}, False), ("Click", {}, False)])
def test_windows_tools_light_it_only_for_a_picture(monkeypatch, changes, tool, args, expected):
    lit = []

    async def exchange(*a):
        lit.append(perception.active())
        return True, "ok"
    monkeypatch.setattr(mcp_hub, "_exchange", exchange)
    assert asyncio.run(mcp_hub._send(mcp_hub.PC_SERVER, tool, args, 1)) == (True, "ok")
    assert lit == [expected] and changes == ([True, False] if expected else [])


def test_looking_is_refused_without_a_flash_when_pictures_are_switched_off(monkeypatch, changes):
    monkeypatch.setattr(desktop_cmd.llm, "for_screen", lambda: None)
    monkeypatch.setattr(screen_click, "can_look", lambda: False)
    asyncio.run(desktop_cmd.look("what is this"))
    assert asyncio.run(screen_click.locate(1, "the button")) is None
    assert changes == []


def test_our_own_bar_is_painted_out_of_the_proof_that_a_click_worked(monkeypatch):
    from types import SimpleNamespace

    def rect(hwnd, ref):
        ref._obj[:] = [110, 100, 129, 109]
    monkeypatch.setattr(screen_click, "_u", SimpleNamespace(
        FindWindowW=lambda _, title: 7 if title == "Slipstream bar" else 0, IsWindowVisible=lambda h: True, GetWindowRect=rect), raising=False)
    plain, lit = Image.new("RGB", (100, 50)), Image.new("RGB", (100, 50))
    lit.paste((56, 198, 255), (10, 0, 30, 10))
    assert plain.tobytes() != lit.tobytes()
    assert screen_click._without_us(plain, 100, 100).tobytes() == screen_click._without_us(lit, 100, 100).tobytes()
