"""Every link and browser task goes to the Windows default browser and no other. Windows' answer is faked here, so these run on
any OS; nothing below shows that a real browser opens."""
import asyncio
import json
import pathlib
import re

import pytest

from app import browser_runtime, default_browser, slipstream, tools_ext, windows_layout

ROOT = pathlib.Path(__file__).resolve().parents[2]


@pytest.fixture
def windows(monkeypatch, tmp_path):
    """set(name) makes that program the default browser; "" leaves Windows without one. Returns what was started."""
    started = []

    def set_default(name, exists=True):
        exe = tmp_path / name
        if name and exists:
            exe.write_text("")
        monkeypatch.setattr(default_browser, "_ask", lambda what, scheme: str(exe) if name and what == 2 else "")
        return started
    monkeypatch.setattr(default_browser.sys, "platform", "win32")
    monkeypatch.setattr(default_browser, "_start", started.append)
    monkeypatch.setattr(windows_layout, "visible_windows", lambda: [])
    monkeypatch.setattr(slipstream, "relay_ready", lambda: False)
    return set_default


@pytest.mark.parametrize("name", ["chrome.exe", "brave.exe", "msedge.exe", "firefox.exe"])
def test_a_link_is_handed_to_whatever_the_default_is(windows, name):
    started = windows(name)
    assert slipstream.open_problem("https://example.com/a") == "" and started == ["https://example.com/a"]
    assert windows_layout.browser_exe().endswith(name)                # tiled windows use the same one


@pytest.mark.parametrize("name,exists,said", [("", False, "no default browser"), ("OpenWith.exe", True, "no default browser"),
                                             ("gone.exe", False, "is missing")])
def test_without_a_usable_default_nothing_else_is_opened(windows, name, exists, said):
    started = windows(name, exists)
    out = json.loads(asyncio.run(tools_ext.open_site("bbc.com", device="desktop")))
    assert out["status"] == "failed" and said in out["error"] and "Default apps" in out["error"] and started == []
    assert said in windows_layout.open_tiled(2)["error"] or not windows_layout.available()


def test_a_failed_start_is_explained(windows, monkeypatch):
    windows("chrome.exe")

    def broken(url):
        raise OSError(1155, "No application is associated")
    monkeypatch.setattr(default_browser, "_start", broken)
    assert "could not start your default browser" in slipstream.open_problem("https://example.com")


def test_a_store_browser_without_a_program_path_still_opens(windows, monkeypatch):
    started = windows("")
    monkeypatch.setattr(default_browser, "_ask", lambda what, scheme: "Some.Browser_1!App" if what == 21 else "")
    assert slipstream.open_problem("https://example.com") == "" and started == ["https://example.com"]


def test_a_site_open_in_another_browser_is_not_brought_up(windows, monkeypatch):
    """The cause of "it sometimes opens Edge": any browser's window with the site in its title used to count as open."""
    started = windows("chrome.exe")
    monkeypatch.setattr(windows_layout, "visible_windows", lambda: [(7, "YouTube - Microsoft Edge"), (8, "YouTube - Google Chrome")])
    monkeypatch.setattr(windows_layout, "_exe_of", lambda h: {7: "msedge.exe", 8: "chrome.exe"}[h])
    assert windows_layout.existing_window("https://www.youtube.com/") == 8
    assert windows_layout.existing_window("https://www.youtube.com/", exe="msedge.exe") == 7        # when Edge was named
    monkeypatch.setattr(windows_layout, "visible_windows", lambda: [(7, "YouTube - Microsoft Edge")])
    monkeypatch.setattr("sys.platform", "win32")
    assert slipstream.open_url("https://www.youtube.com/") and started == ["https://www.youtube.com/"]


class FakeChromium:
    def __init__(self, fail=False):
        self.launched, self.fail = [], fail

    async def launch(self, **options):
        self.launched.append(options)
        if self.fail:
            raise RuntimeError("refused")
        return self

    def is_connected(self):
        return True

    async def close(self):
        pass

    async def new_context(self, **_):
        return type("Context", (), {"pages": []})()


@pytest.fixture
def automation(monkeypatch):
    fake = FakeChromium()

    async def playwright():
        return type("Playwright", (), {"chromium": fake})()
    monkeypatch.setattr(browser_runtime, "_playwright", playwright)
    monkeypatch.setattr(browser_runtime, "_lock", asyncio.Lock())
    for name in ("_local_browser", "_local_context", "_local_exe"):
        monkeypatch.setattr(browser_runtime, name, None)
    return fake


def test_browser_tasks_run_in_the_default_browser_and_follow_a_change(windows, automation):
    async def go():
        windows("chrome.exe")
        await browser_runtime._local_ctx()
        await browser_runtime._local_ctx()                   # still open: used again
        windows("brave.exe")
        await browser_runtime._local_ctx()
    asyncio.run(go())
    assert [pathlib.Path(o["executable_path"]).name for o in automation.launched] == ["chrome.exe", "brave.exe"]
    assert all("channel" not in o for o in automation.launched)


def test_browser_tasks_explain_instead_of_using_another_browser(windows, automation):
    windows("firefox.exe")
    with pytest.raises(default_browser.BrowserError, match="Firefox"):
        asyncio.run(browser_runtime._local_ctx())
    assert automation.launched == []
    windows("chrome.exe")
    automation.fail = True
    with pytest.raises(default_browser.BrowserError, match="Chrome"):
        asyncio.run(browser_runtime._local_ctx())
    assert len(automation.launched) == 1


def test_no_other_code_starts_a_browser():
    allowed = {"default_browser.py"}
    for folder in ("backend/app", "desktop"):
        for file in (ROOT / folder).glob("*.py"):
            text = file.read_text(encoding="utf-8")
            if file.name not in allowed:
                assert not re.search(r"webbrowser\.(open|get)|import webbrowser|channel=[\"']msedge", text), file.name
