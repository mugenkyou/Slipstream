"""Type into a Windows app the way a person does: bring its window to the front, then send keys.
Used for the instant demos ("search 30 plus 44" in Calculator, "top left: open YouTube" in a tiled browser)."""
from __future__ import annotations

import ctypes
import sys
import time
from ctypes import wintypes

from .pc import control

if sys.platform == "win32":
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

INPUT_KEYBOARD, KEYEVENTF_KEYUP, KEYEVENTF_UNICODE = 1, 0x2, 0x4
OURS = 0x511B          # stamped on every key Slipstream types, so its own Esc is never taken for the user's "stop"
VK = {"enter": 0x0D, "esc": 0x1B, "ctrl": 0x11, "alt": 0x12, "shift": 0x10, "l": 0x4C, "a": 0x41, "back": 0x08, "t": 0x54, "n": 0x4E}

VK.update({c: ord(c.upper()) for c in "abcdefghijklmnopqrstuvwxyz0123456789"})
VK.update({"tab": 0x09, "space": 0x20, "delete": 0x2E, "backspace": 0x08, "up": 0x26, "down": 0x28, "left": 0x25,
           "right": 0x27, "home": 0x24, "end": 0x23, "pageup": 0x21, "pagedown": 0x22, "win": 0x5B, "escape": 0x1B,
           "return": 0x0D})
VK.update({f"f{i}": 0x6F + i for i in range(1, 13)})


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class _U(ctypes.Union):
    _fields_ = [("ki", KEYBDINPUT), ("pad", ctypes.c_byte * 32)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("u", _U)]


def _send(events: list[tuple[int, int, int]]) -> None:
    control.check()
    arr = (INPUT * len(events))()
    for i, (vk, scan, flags) in enumerate(events):
        arr[i].type = INPUT_KEYBOARD
        arr[i].u.ki = KEYBDINPUT(vk, scan, flags, 0, OURS)
    sent = user32.SendInput(len(events), arr, ctypes.sizeof(INPUT))
    if sent is not None and sent != len(events):
        raise RuntimeError("Windows accepted only part of the input")


def key(*names: str) -> None:
    """Press a key or a combination: key("ctrl", "l"), key("enter")."""
    codes = [VK[n] for n in names]
    _send([(c, 0, 0) for c in codes] + [(c, 0, KEYEVENTF_KEYUP) for c in reversed(codes)])


# Windows 11 Notepad and other WinUI/Store apps read typed characters late and repeat the newest one over the ones they
# have not read yet (measured: 16-character bursts garbled most of the text; one character per 30 ms garbled none).
# shortcut: known window classes only; use the clipboard or UI Automation if long notes become too slow.
_SLOW_CLASSES = {"Notepad", "WinUIDesktopWin32WindowClass", "ApplicationFrameWindow"}


def _pace(hwnd: int) -> tuple[int, float]:
    """(characters per burst, pause after it) for the window being typed into."""
    name = ctypes.create_unicode_buffer(80)
    user32.GetClassNameW(hwnd or user32.GetForegroundWindow(), name, 80)
    return (1, 0.03) if name.value in _SLOW_CLASSES else (16, 0.005)


def type_text(text: str, hwnd: int = 0, check_focus=None) -> None:
    """Type into the window in front. With `hwnd`, stop as soon as another window takes the focus: the rest of the text
    would land in whatever is now in front."""
    events = []
    start = 0
    burst, pause = _pace(hwnd)
    for i, ch in enumerate(text):
        if ch == "\n":
            units = [(VK["enter"], 0, 0), (VK["enter"], 0, KEYEVENTF_KEYUP)]
        else:
            raw = ch.encode("utf-16-le")
            units = [(0, int.from_bytes(raw[j:j+2], "little"), KEYEVENTF_UNICODE | flag)
                     for j in range(0, len(raw), 2) for flag in (0, KEYEVENTF_KEYUP)]
        events.extend(units)
        if i + 1 - start < burst and ch != "\n" and i + 1 < len(text):
            continue
        control.check()
        if check_focus:
            check_focus()
        if hwnd and user32.GetForegroundWindow() != hwnd:
            raise RuntimeError(f"another window took the focus after {start} of {len(text)} characters, so typing stopped")
        _send(events)
        start, events = i + 1, []
        time.sleep(pause)


def title(hwnd: int) -> str:
    n = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(n + 1)
    user32.GetWindowTextW(hwnd, buf, n + 1)
    return buf.value


def find(title_exact: str) -> int:
    """The real window with this exact title. A Store app (Calculator) also has a hidden inner window of the same name,
    which FindWindowW returned and which can never take the focus."""
    dwm, found = ctypes.WinDLL("dwmapi"), []
    proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def cb(hwnd, _):
        if user32.IsWindowVisible(hwnd) and title(hwnd) == title_exact:
            cloaked, cls = wintypes.DWORD(), ctypes.create_unicode_buffer(80)
            dwm.DwmGetWindowAttribute(wintypes.HWND(hwnd), 14, ctypes.byref(cloaked), 4)
            user32.GetClassNameW(hwnd, cls, 80)
            if not cloaked.value or user32.IsIconic(hwnd):
                found.append((cls.value == "Windows.UI.Core.CoreWindow", hwnd))
        return True
    user32.EnumWindows(proc(cb), 0)
    return min(found, key=lambda f: f[0])[1] if found else 0


def wait_for(title_exact: str, timeout: float = 6.0) -> int:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        h = find(title_exact)
        if h and user32.IsWindowVisible(h):
            return h
        time.sleep(0.1)
    return 0


def focus(hwnd: int) -> bool:
    """Bring a window to the front. Windows only lets the foreground app do that, so first tap Alt (which lifts the
    restriction) and, if needed, join the foreground thread's input for a moment."""
    if not hwnd or not user32.IsWindow(hwnd):
        return False
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, 9)                       # SW_RESTORE
    if user32.GetForegroundWindow() == hwnd:
        return True                                      # a needless Alt tap would open the app's menu keys
    key("alt")
    user32.SetForegroundWindow(hwnd)
    if user32.GetForegroundWindow() != hwnd:
        fg = user32.GetForegroundWindow()
        a = user32.GetWindowThreadProcessId(fg, None)
        b = kernel32.GetCurrentThreadId()
        user32.AttachThreadInput(b, a, True)
        user32.BringWindowToTop(hwnd)
        user32.SetForegroundWindow(hwnd)
        user32.AttachThreadInput(b, a, False)
    time.sleep(0.08)
    return user32.GetForegroundWindow() == hwnd
