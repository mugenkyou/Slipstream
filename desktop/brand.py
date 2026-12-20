"""Slipstream's brand on the desktop: the assistant's state, and the system-wide Slipstream cursor.

set_assistant_state() is the single source of truth: the tray icon, the floating avatar and the cursor subscribe to it.

The system cursor is the one thing that could outlive the app, so it is restored by three independent routes: switching
the setting off / normal exit (restore()), a small guard process that waits for this process to die (a forced kill runs
no exit handlers), and recover() on the next start. Restoring means reloading the user's own registry scheme.

  python desktop/brand.py --guard <pid>      (internal) restore the cursors when <pid> ends
"""
from __future__ import annotations

import atexit
import json
import os
import pathlib
import subprocess
import sys
import threading

ASSETS = pathlib.Path(__file__).resolve().parent / "assets" / "brand"
STATES = ("idle", "listening", "thinking", "working", "paused", "error", "done")
CURSORS = {"idle": "slipstream-normal.cur", "listening": "slipstream-listening.cur", "thinking": "slipstream-busy.ani",
           "working": "slipstream-working.ani", "paused": "slipstream-paused.cur",
           "error": "slipstream-unavailable.cur", "done": "slipstream-done.cur"}
DONE_SECONDS = 1.5
USING = ("listening", "thinking", "working", "done")      # any other state: the user's own arrow


class AssistantState:
    def __init__(self) -> None:
        self.state = "idle"
        self.listeners: list = []
        self._timer: threading.Timer | None = None
        self._lock = threading.RLock()

    def set(self, state: str) -> bool:
        if state not in STATES:
            return False
        with self._lock:
            if self._timer:
                self._timer.cancel()
                self._timer = None
            self.state = state
            for listener in self.listeners:
                try:
                    listener(state)
                except Exception as exc:                       # one broken surface must not stop the others
                    print("state listener:", exc)
            if state == "done":
                self._timer = threading.Timer(DONE_SECONDS, self.set, ["idle"])
                self._timer.daemon = True
                self._timer.start()
        return True


class LoadFollower:
    """Work started anywhere (web app, phone, a schedule) shows on this PC too, while the bar's page sleeps."""

    def __init__(self, hub: AssistantState) -> None:
        self.hub, self.auto = hub, False              # auto: "working" was set by us, not by the bar's page

    def follow(self, load: dict) -> None:
        busy = bool(load.get("pc_busy")) or load.get("active", 0) > 0
        if busy and self.hub.state in ("idle", "done"):
            self.auto = True
            self.hub.set("working")
        elif not busy and self.auto:
            self.auto = False
            if self.hub.state == "working":
                self.hub.set("idle")


assistant = AssistantState()
set_assistant_state = assistant.set


def animations_on() -> bool:
    """Windows Settings > Accessibility > Visual effects > Animation effects."""
    try:
        import ctypes
        on = ctypes.c_int(1)
        ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(on), 0)      # SPI_GETCLIENTAREAANIMATION
        return bool(on.value)
    except (AttributeError, OSError):
        return True


# ---- system-wide cursor ----
OCR_NORMAL, OCR_APPSTARTING = 32512, 32650
SPI_SETCURSORS = 0x57


def _data() -> pathlib.Path:
    path = pathlib.Path(os.getenv("LOCALAPPDATA") or pathlib.Path.home()) / "Slipstream"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _reload_scheme() -> None:
    import ctypes
    ctypes.windll.user32.SystemParametersInfoW(SPI_SETCURSORS, 0, None, 0)


def restore_system_cursors() -> None:
    """Put back the cursors of the user's own Windows scheme."""
    _reload_scheme()
    (_data() / "cursor-on").unlink(missing_ok=True)


def _backup() -> None:
    """Keep a copy of HKCU\\Control Panel\\Cursors (nothing here writes it; this is for the user's safety)."""
    target = _data() / "cursor-backup.json"
    if target.exists():
        return
    import winreg
    values = {}
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Control Panel\Cursors") as key:
        for index in range(winreg.QueryInfoKey(key)[1]):
            name, value, kind = winreg.EnumValue(key, index)
            values[name] = [value, kind]
    target.write_text(json.dumps(values, indent=1), encoding="utf-8")


def _load(name: str):
    import ctypes
    from ctypes import wintypes
    load = ctypes.windll.user32.LoadImageW
    load.argtypes = [wintypes.HINSTANCE, wintypes.LPCWSTR, wintypes.UINT, ctypes.c_int, ctypes.c_int, wintypes.UINT]
    load.restype = wintypes.HANDLE
    return load(None, str(ASSETS / "cursors" / name), 2, 0, 0, 0x10 | 0x40)          # IMAGE_CURSOR, FROMFILE | DEFAULTSIZE


def _set(name: str, role: int) -> None:
    import ctypes
    from ctypes import wintypes
    handle = _load(name)                       # SetSystemCursor destroys the handle it gets: load a fresh one each time
    if handle:
        put = ctypes.windll.user32.SetSystemCursor
        put.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        put(handle, role)


def _start_guard() -> None:
    """Spawn the guard through a short-lived middle process, so ending this app's whole process tree can't take it too."""
    pythonw = pathlib.Path(sys.executable).with_name("pythonw.exe")
    exe = str(pythonw if pythonw.exists() else sys.executable)
    subprocess.Popen([exe, __file__, "--spawn-guard", str(os.getpid())], creationflags=subprocess.CREATE_NO_WINDOW)


class SystemCursor:
    def __init__(self) -> None:
        self.on = False
        self._lock = threading.RLock()

    def enable(self, on: bool, state: str) -> None:
        with self._lock:
            if on == self.on:
                return
            self.on = on
            if not on:
                restore_system_cursors()
                return
            _backup()
            (_data() / "cursor-on").write_text(str(os.getpid()))
            _start_guard()
            atexit.register(self.close)
            self.apply(state)

    def apply(self, state: str) -> None:
        with self._lock:
            if not self.on:
                return
            _reload_scheme()                   # also drops the last state's arrow and busy ring
            if state not in USING:
                return
            _set(CURSORS[state], OCR_NORMAL)
            if state == "working":
                _set(CURSORS["working"], OCR_APPSTARTING)

    def close(self) -> None:
        self.enable(False, "idle")


def recover() -> None:
    """A previous run ended without restoring (power cut, everything killed at once)."""
    if (_data() / "cursor-on").exists():
        restore_system_cursors()


def install_scheme() -> None:
    """Run cursors/install.inf (it copies into %WINDIR%\\Cursors, so Windows asks for permission), then open Pointers."""
    import ctypes
    from ctypes import wintypes

    class ExecuteInfo(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("fMask", wintypes.ULONG), ("hwnd", wintypes.HWND), ("lpVerb", wintypes.LPCWSTR),
                    ("lpFile", wintypes.LPCWSTR), ("lpParameters", wintypes.LPCWSTR), ("lpDirectory", wintypes.LPCWSTR),
                    ("nShow", ctypes.c_int), ("hInstApp", wintypes.HINSTANCE), ("lpIDList", ctypes.c_void_p),
                    ("lpClass", wintypes.LPCWSTR), ("hkeyClass", wintypes.HKEY), ("dwHotKey", wintypes.DWORD),
                    ("hIcon", wintypes.HANDLE), ("hProcess", wintypes.HANDLE)]

    inf = ASSETS / "cursors" / "install.inf"
    shell = ctypes.windll.shell32
    info = ExecuteInfo(cbSize=ctypes.sizeof(ExecuteInfo), fMask=0x40, lpVerb="runas", lpFile="rundll32.exe", nShow=1,   # NOCLOSEPROCESS
                       lpParameters=f"setupapi,InstallHinfSection DefaultInstall 132 {inf}")
    if not shell.ShellExecuteExW(ctypes.byref(info)) or not info.hProcess:
        return                                                    # the user said no
    ctypes.windll.kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    ctypes.windll.kernel32.WaitForSingleObject(info.hProcess, 120000)
    ctypes.windll.kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    ctypes.windll.kernel32.CloseHandle(info.hProcess)
    ctypes.windll.user32.MessageBoxW(None, 'Now pick "Slipstream" under Mouse settings > Pointers > Scheme, then OK.',
                                     "Slipstream", 0x40 | 0x40000)
    shell.ShellExecuteW(None, "open", "control.exe", "main.cpl,,1", None, 1)


def _guard(pid: int) -> None:
    import ctypes
    from ctypes import wintypes
    kernel = ctypes.windll.kernel32
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    handle = kernel.OpenProcess(0x00100000, False, pid)           # SYNCHRONIZE
    if handle:
        kernel.WaitForSingleObject(handle, 0xFFFFFFFF)
    marker = _data() / "cursor-on"
    if marker.exists() and marker.read_text().strip() == str(pid):     # not if a newer bar has taken over
        restore_system_cursors()


if __name__ == "__main__":
    if sys.argv[1:2] == ["--spawn-guard"]:
        subprocess.Popen([sys.executable, __file__, "--guard", sys.argv[2]], creationflags=subprocess.CREATE_NO_WINDOW)
    elif sys.argv[1:2] == ["--guard"]:
        _guard(int(sys.argv[2]))
