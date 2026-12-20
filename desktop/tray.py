"""The notification-area icon: one .ico per assistant state, tooltip "Slipstream — <State>", and a small menu.

Raw Shell_NotifyIcon, so Windows picks the matching frame from the brand .ico (nothing is re-encoded or resampled)."""
from __future__ import annotations

import ctypes
import threading
from ctypes import wintypes

from brand import ASSETS, STATES, set_assistant_state
from orb import WNDCLASSW, WNDPROC, kernel32, user32

WM_TRAY, WM_STATE, WM_DESTROY = 0x8001, 0x8002, 0x0002
NIM_ADD, NIM_MODIFY, NIM_DELETE = 0, 1, 2


class NOTIFYICONDATAW(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("hWnd", wintypes.HWND), ("uID", wintypes.UINT), ("uFlags", wintypes.UINT),
                ("uCallbackMessage", wintypes.UINT), ("hIcon", wintypes.HICON), ("szTip", wintypes.WCHAR * 128),
                ("dwState", wintypes.DWORD), ("dwStateMask", wintypes.DWORD), ("szInfo", wintypes.WCHAR * 256),
                ("uVersion", wintypes.UINT), ("szInfoTitle", wintypes.WCHAR * 64), ("dwInfoFlags", wintypes.DWORD),
                ("guidItem", ctypes.c_byte * 16), ("hBalloonIcon", wintypes.HICON)]


def load_icon(path, size: int):
    load = user32.LoadImageW
    load.argtypes = [wintypes.HINSTANCE, wintypes.LPCWSTR, wintypes.UINT, ctypes.c_int, ctypes.c_int, wintypes.UINT]
    load.restype = wintypes.HANDLE
    return load(None, str(path), 1, size, size, 0x10)                 # IMAGE_ICON, LR_LOADFROMFILE


class Tray:
    def __init__(self, menu, on_open=None) -> None:
        """`menu()` returns [(label, checked, action)], with None for a separator."""
        self.menu = menu
        self.on_open = on_open                                        # left click; without it, the menu
        self.state = "idle"
        self.hwnd = None
        self._ready = threading.Event()
        self._thread = threading.Thread(target=self._run, name="slipstream-tray", daemon=True)
        self._thread.start()
        self._ready.wait(10)

    def set_state(self, state: str) -> None:
        self.state = state
        if self.hwnd:
            user32.PostMessageW(self.hwnd, WM_STATE, 0, 0)

    def notify(self, title: str, text: str) -> None:
        """A Windows notification from the tray icon."""
        if not self.hwnd:
            return
        data = NOTIFYICONDATAW(cbSize=ctypes.sizeof(NOTIFYICONDATAW), hWnd=self.hwnd, uID=1, uFlags=0x10,   # NIF_INFO
                               szInfo=text[:255], szInfoTitle=title[:63], dwInfoFlags=0x1)
        ctypes.windll.shell32.Shell_NotifyIconW(NIM_MODIFY, ctypes.byref(data))

    def close(self) -> None:
        if self.hwnd:
            user32.PostMessageW(self.hwnd, 0x0010, 0, 0)               # WM_CLOSE -> WM_DESTROY on the tray's thread
            self._thread.join(3)

    def _notify(self, action: int) -> None:
        data = NOTIFYICONDATAW(cbSize=ctypes.sizeof(NOTIFYICONDATAW), hWnd=self.hwnd, uID=1,
                               uFlags=0x1 | 0x2 | 0x4, uCallbackMessage=WM_TRAY,       # MESSAGE | ICON | TIP
                               hIcon=self.icons[self.state], szTip=f"Slipstream — {self.state.title()}")
        ctypes.windll.shell32.Shell_NotifyIconW(action, ctypes.byref(data))

    def _run(self) -> None:
        try:
            user32.SetThreadDpiAwarenessContext(wintypes.HANDLE(-4))
        except Exception:
            pass
        size = user32.GetSystemMetricsForDpi(49, user32.GetDpiForSystem() or 96)       # SM_CXSMICON
        self.icons = {s: load_icon(ASSETS / "tray" / f"tray-{s}.ico", size) for s in STATES}
        self._taskbar_created = user32.RegisterWindowMessageW("TaskbarCreated")
        self._proc = WNDPROC(self._wndproc)
        hinst = kernel32.GetModuleHandleW(None)
        wc = WNDCLASSW(lpfnWndProc=self._proc, hInstance=hinst, lpszClassName="SlipstreamTray")
        user32.RegisterClassW(ctypes.byref(wc))
        self.hwnd = user32.CreateWindowExW(0, "SlipstreamTray", "Slipstream tray", 0, 0, 0, 0, 0, None, None, hinst, None)
        self._notify(NIM_ADD)
        self._ready.set()
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))

    def _show_menu(self) -> None:
        user32.CreatePopupMenu.restype = wintypes.HMENU
        append = user32.AppendMenuW
        append.argtypes = [wintypes.HMENU, wintypes.UINT, ctypes.c_size_t, wintypes.LPCWSTR]
        menu, states = user32.CreatePopupMenu(), user32.CreatePopupMenu()
        actions = []
        for item in self.menu():
            if item is None:
                append(menu, 0x800, 0, None)
                continue
            label, checked, action = item
            actions.append(action)
            append(menu, 0x8 if checked else 0, len(actions), label)
        for state in STATES:
            actions.append(lambda s=state: set_assistant_state(s))
            append(states, 0x8 if state == self.state else 0, len(actions), state.title())
        append(menu, 0x10, states, "Debug: assistant state")
        point = wintypes.POINT()
        user32.GetCursorPos(ctypes.byref(point))
        user32.SetForegroundWindow(self.hwnd)                           # so the menu closes on an outside click
        track = user32.TrackPopupMenu
        track.argtypes = [wintypes.HMENU, wintypes.UINT, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.HWND, ctypes.c_void_p]
        chosen = track(menu, 0x100 | 0x2, point.x, point.y, 0, self.hwnd, None)        # RETURNCMD | RIGHTBUTTON
        user32.DestroyMenu(menu)
        if chosen:
            threading.Thread(target=actions[chosen - 1], daemon=True).start()

    def _wndproc(self, hwnd, msg, wparam, lparam):
        if msg == WM_STATE:
            self._notify(NIM_MODIFY)
            return 0
        if msg == WM_TRAY:
            if lparam & 0xFFFF == 0x0202 and self.on_open:              # left button up
                threading.Thread(target=self.on_open, daemon=True).start()
            elif lparam & 0xFFFF in (0x0202, 0x0205):                   # left or right button up
                self._show_menu()
            return 0
        if msg == self._taskbar_created:                                # Explorer restarted
            self._notify(NIM_ADD)
            return 0
        if msg == WM_DESTROY:
            self._notify(NIM_DELETE)
            user32.PostQuitMessage(0)
            return 0
        return user32.DefWindowProcW(hwnd, msg, wparam, lparam)
