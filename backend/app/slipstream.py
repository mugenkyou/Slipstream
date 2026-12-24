"""Visibility and launch state for the local Windows floating bar."""

import logging
import os
import subprocess
import time
from urllib.parse import urlsplit

from . import db
from .config import REPO_DIR

log = logging.getLogger("slipstream.desktop")
DESKTOP = REPO_DIR / "desktop"
SCRIPT = DESKTOP / "the_slipstream.py"
PYTHON = DESKTOP / ".venv" / "Scripts" / "python.exe"
_last_seen = None
_launch = None


def _shell() -> bool:
    return os.getenv("SLIPSTREAM_SHELL") == "1"      # the desktop app is running and owns the bar


def available() -> bool:
    return os.name == "nt" and SCRIPT.is_file() and (_shell() or PYTHON.is_file())


def visible() -> bool:
    setting = db.get("app_settings", "key", "slipstream_visible")
    if setting is None:                       # never chosen: it comes with the app, but not on top of first-run setup
        from . import desktop_app
        return not _shell() or desktop_app.onboarded()
    return setting["value"] == "1"


def style() -> str:
    """How Slipstream shows on the desktop, the user's choice: "bar" (the notification bar) or "round" (a floating circle
    that opens the bar when clicked)."""
    setting = db.get("app_settings", "key", "slipstream_style")
    return setting["value"] if setting and setting["value"] in ("bar", "round") else "bar"


def set_style(value: str) -> str:
    value = value if value in ("bar", "round") else "bar"
    db.execute("INSERT OR REPLACE INTO app_settings (key, value) VALUES (?, ?)", ["slipstream_style", value])
    return value


FLAGS = {"cursor_everywhere": False, "companion": False,        # on/off desktop settings, until the user chooses
         "keep_island": True}                                   # the bar stays when the main window is closed


def flag(name: str) -> bool:
    setting = db.get("app_settings", "key", f"slipstream_{name}")
    return setting["value"] == "1" if setting else FLAGS[name]


def set_flag(name: str, value: bool) -> None:
    db.execute("INSERT OR REPLACE INTO app_settings (key, value) VALUES (?, ?)", [f"slipstream_{name}", "1" if value else "0"])


def desktop_settings() -> dict:
    return {name: flag(name) for name in FLAGS}


def queue_command(command: dict) -> None:
    _commands.append(command)
    del _commands[:-20]                       # never let a disconnected bar build up a pile of old commands


def heartbeat() -> bool:
    global _last_seen
    _last_seen = time.monotonic()
    return visible()


def running() -> bool:
    return ((_last_seen is not None and time.monotonic() - _last_seen <= 5)
            or (_launch is not None and _launch.poll() is None))


_commands: list[dict] = []


def relay_ready() -> bool:
    """True on a server with no Windows desktop of its own (the cloud) while Slipstream bar is connected: PC actions are then sent to the bar."""
    return not available() and running()


def open_url(url: str) -> bool:
    return not open_problem(url)


def open_problem(url: str) -> str:
    """Open a link on the user's PC: "" when it was opened, else why not, in plain words. On this PC's own backend that is the
    default browser; on a hosted server the link goes to Slipstream bar, which picks it up on its next heartbeat (within a
    second) and opens it on the PC."""
    import sys
    link = urlsplit(url)                          # the model supplies these: Windows would run a file path as a program
    if link.scheme not in ("http", "https") or not link.hostname:
        return "That is not a web address."
    if sys.platform == "win32":                   # already open on this PC: bring that window up instead of opening it again
        try:
            from . import windows_layout
            h = windows_layout.existing_window(url)
            if h:
                windows_layout.bring_front(h)
                return ""
        except Exception:
            pass
    if relay_ready():
        queue_command({"cmd": "open_url", "url": url})
        return ""
    from . import default_browser, windows_layout
    before = windows_layout.browser_titles()
    try:
        default_browser.open_url(url)
    except default_browser.BrowserError as exc:
        log.warning("could not open a link: %s", exc)
        return str(exc)
    windows_layout.show_browser(before)
    return ""


def take_commands() -> list[dict]:
    out = list(_commands)
    _commands.clear()
    return out


def set_visible(show: bool, *, launch_local: bool = True) -> None:
    global _launch
    if show and launch_local and not _shell() and not running():
        _launch = subprocess.Popen(
            [str(PYTHON), str(SCRIPT)], cwd=DESKTOP,
            creationflags=subprocess.CREATE_NO_WINDOW,
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
    db.execute("INSERT OR REPLACE INTO app_settings (key, value) VALUES (?, ?)", ["slipstream_visible", "1" if show else "0"])
