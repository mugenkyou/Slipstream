"""The browser Windows opens links with, and the only place Slipstream starts one. Standard library only: the desktop app
loads this file by path (desktop/service.py).

Windows is asked (AssocQueryString and the shell), never the registry or a list of programs, so any browser works. When there
is no usable default this says so; it never picks another browser. Python's webbrowser module does (Firefox, Opera, ...)."""
from __future__ import annotations

import ntpath
import os
import sys

SETTINGS_HINT = "Choose one in Windows Settings > Apps > Default apps."
NOT_CHROMIUM = {"firefox.exe", "waterfox.exe", "librewolf.exe", "floorp.exe", "zen.exe", "iexplore.exe"}
_EXECUTABLE, _APP_ID = 2, 21                 # ASSOCSTR


class BrowserError(RuntimeError):
    """Said to the user as it is."""


def _ask(what: int, scheme: str) -> str:
    import ctypes
    from ctypes import wintypes
    size, buf = wintypes.DWORD(2048), ctypes.create_unicode_buffer(2048)
    failed = ctypes.windll.shlwapi.AssocQueryStringW(0x1000, what, scheme, "open", buf, ctypes.byref(size))    # ASSOCF_IS_PROTOCOL
    return "" if failed else buf.value


def executable(scheme: str = "https") -> str:
    """The full path of the default browser. Raises BrowserError when Windows has no usable one."""
    exe = _ask(_EXECUTABLE, scheme)
    if not exe or ntpath.basename(exe).lower() == "openwith.exe":              # Windows' own "how do you want to open this?"
        raise BrowserError(f"Windows has no default browser for {scheme} links. {SETTINGS_HINT}")
    if not os.path.isfile(exe):
        raise BrowserError(f"Your default browser is missing ({exe}). Reinstall it, or pick another. {SETTINGS_HINT}")
    return exe


def chromium() -> str:
    """The default browser, for the browser agent, which can only drive the Chromium family."""
    exe = executable()
    if ntpath.basename(exe).lower() in NOT_CHROMIUM:
        raise BrowserError(f"Slipstream can open sites in your default browser ({name(exe)}) but cannot click and type in it. Browser "
                           "tasks need Chrome, Edge, Brave or another Chromium browser as the Windows default.")
    return exe


def name(exe: str) -> str:
    stem = ntpath.basename(exe).lower().removesuffix(".exe")
    return {"msedge": "Edge"}.get(stem, stem.capitalize())


def _start(url: str) -> None:
    os.startfile(url)


def open_url(url: str) -> None:
    """Open a web address in the default browser. The caller has checked that it is one. Raises BrowserError."""
    if sys.platform != "win32":
        import webbrowser
        if not webbrowser.open(url):
            raise BrowserError("No browser could be opened.")
        return
    scheme = url.split(":", 1)[0].lower()
    if _ask(_EXECUTABLE, scheme) or not _ask(_APP_ID, scheme):       # a Store browser may have only an app id
        executable(scheme)
    try:
        _start(url)
    except OSError as exc:
        raise BrowserError(f"Windows could not start your default browser ({exc.strerror or exc}). {SETTINGS_HINT}") from exc
