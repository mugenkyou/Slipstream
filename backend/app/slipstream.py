"""Visibility and launch state for the local Windows floating bar."""

import os
import subprocess
import time

from . import db
from .config import REPO_DIR

DESKTOP = REPO_DIR / "desktop"
SCRIPT = DESKTOP / "the_slipstream.py"
PYTHON = DESKTOP / ".venv" / "Scripts" / "python.exe"
_last_seen = None
_launch = None


def available() -> bool:
    return os.name == "nt" and SCRIPT.is_file() and PYTHON.is_file()


def visible() -> bool:
    setting = db.get("app_settings", "key", "slipstream_visible")
    return setting is None or setting["value"] == "1"


def style() -> str:
    """How Slipstream shows on the desktop, the user's choice: "bar" (the notification bar) or "round" (a floating circle
    that opens the bar when clicked)."""
    setting = db.get("app_settings", "key", "slipstream_style")
    return setting["value"] if setting and setting["value"] in ("bar", "round") else "bar"


def set_style(value: str) -> str:
    value = value if value in ("bar", "round") else "bar"
    db.execute("INSERT OR REPLACE INTO app_settings (key, value) VALUES (?, ?)", ["slipstream_style", value])
    return value


def flag(name: str) -> bool:
    """An on/off desktop setting, off until the user switches it on: cursor_everywhere, companion."""
    setting = db.get("app_settings", "key", f"slipstream_{name}")
    return bool(setting) and setting["value"] == "1"


def set_flag(name: str, value: bool) -> None:
    db.execute("INSERT OR REPLACE INTO app_settings (key, value) VALUES (?, ?)", [f"slipstream_{name}", "1" if value else "0"])


def desktop_settings() -> dict:
    return {"cursor_everywhere": flag("cursor_everywhere"), "companion": flag("companion")}


_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def autostart() -> bool:
    """Is Slipstream in this Windows user's sign-in list? (Task Manager > Startup apps shows the same entry.)"""
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY) as key:
            winreg.QueryValueEx(key, "Slipstream")
        return True
    except OSError:
        return False


def set_autostart(on: bool) -> None:
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, _RUN_KEY) as key:
        if on:
            command = f'"{PYTHON.with_name("pythonw.exe")}" "{DESKTOP / "launch_slipstream.pyw"}"'
            winreg.SetValueEx(key, "Slipstream", 0, winreg.REG_SZ, command)
        elif autostart():
            winreg.DeleteValue(key, "Slipstream")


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
    """Open a link on the user's PC. On this PC's own backend that is the local browser; on a hosted server the link goes to
    Slipstream bar, which picks it up on its next heartbeat (within a second) and opens it on the PC."""
    import sys
    if sys.platform == "win32":                   # already open on this PC: bring that window up instead of opening it again
        try:
            from . import windows_layout
            h = windows_layout.existing_window(url)
            if h:
                windows_layout.bring_front(h)
                return True
        except Exception:
            pass
    if relay_ready():
        queue_command({"cmd": "open_url", "url": url})
        return True
    import webbrowser
    return webbrowser.open(url)


def take_commands() -> list[dict]:
    out = list(_commands)
    _commands.clear()
    return out


def set_visible(show: bool, *, launch_local: bool = True) -> None:
    global _launch
    if show and launch_local and not running():
        _launch = subprocess.Popen(
            [str(PYTHON), str(SCRIPT)], cwd=DESKTOP,
            creationflags=subprocess.CREATE_NO_WINDOW,
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
    db.execute("INSERT OR REPLACE INTO app_settings (key, value) VALUES (?, ?)", ["slipstream_visible", "1" if show else "0"])
