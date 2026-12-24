"""Slipstream bar: Slipstream as a thin floating bar in the top-right corner of the screen, over every app and the desktop.
It stays on top while you work, and keeps running in the background when you hide it from the app.

Drag it to move, use the keyboard button to type, or press Ctrl+Space to mute and unmute.
Uses Windows' built-in Edge WebView2 (via pywebview) —
no Electron.

Run:  desktop/.venv/Scripts/python desktop/the_slipstream.py      (backend must be running on :8080)
"""

from __future__ import annotations

import os
import pathlib
import json
import threading
import time
import urllib.request
from types import SimpleNamespace
from urllib.parse import urlsplit

import webview

import brand
import island
import service
from island import H_MAX, PILL_H, W

BACKEND = os.getenv("SLIPSTREAM_URL", f"http://127.0.0.1:{os.getenv('PORT', '8080')}").rstrip("/")
_ROOT = pathlib.Path(__file__).resolve().parent.parent
TOKEN = os.getenv("APP_TOKEN", "") or service.saved_token(_ROOT, _ROOT / "backend" / os.getenv("DATA_DIR", "data"))
HEADERS = {"X-Equal-Token": TOKEN} if TOKEN else {}
default_browser = service.backend_module(_ROOT, "default_browser")
H_COLLAPSED = PILL_H
TOP_GAP = 8                      # the island hangs from the top centre of the screen
BACKGROUND = "#0B0D12"           # the window behind the page: the island is always dark


def _hwnd(win: "webview.Window") -> int:
    """0 when it is gone. Form.Handle makes a new window when there is none, on whichever thread asks: read while the bar
    was closing, that left a window nobody answers for, and quitting waited for it forever."""
    import ctypes
    known = getattr(win, "slipstream_hwnd", 0)
    if known and ctypes.windll.user32.IsWindow(known):
        return known
    try:
        form = win.native
        win.slipstream_hwnd = int(form.Handle.ToInt64()) if form.IsHandleCreated else 0
        return win.slipstream_hwnd
    except Exception:                                   # not on the UI thread, or another GUI backend
        return ctypes.windll.user32.FindWindowW(None, win.title)


def _shape(win: "webview.Window", size: tuple[int, int]) -> None:
    """Clip the window to the island, so nothing else shows or takes clicks."""
    try:
        import ctypes
        from ctypes import wintypes
        user32, gdi32 = ctypes.windll.user32, ctypes.windll.gdi32
        hwnd = _hwnd(win)
        rect = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        left, top, right, bottom, corner = island.region(*size, (rect.right - rect.left) / W)   # physical px per CSS px
        shape = gdi32.CreateRoundRectRgn(left, top, right, bottom, corner, corner)
        if not user32.SetWindowRgn(hwnd, shape, True):
            gdi32.DeleteObject(shape)
    except Exception as e:
        print("shape:", e)


NOACTIVATE, TOOLWINDOW, APPWINDOW = 0x08000000, 0x80, 0x40000


def _exstyle(win: "webview.Window", add: int = 0, remove: int = 0) -> None:
    try:
        import ctypes
        user32, hwnd = ctypes.windll.user32, _hwnd(win)
        user32.SetWindowLongW(hwnd, -20, (user32.GetWindowLongW(hwnd, -20) | add) & ~remove)
    except Exception as e:
        print("window style:", e)


def _dress(win: "webview.Window") -> None:
    """No taskbar button, and a click does not take the keyboard from the app you are working in."""
    try:
        import ctypes
        user32, hwnd = ctypes.windll.user32, _hwnd(win)
        shown = user32.IsWindowVisible(hwnd)
        if shown:
            user32.ShowWindow(hwnd, 0)                     # the taskbar only notices a style change across a hide
        # pywebview turns the dark backdrop back on at every Windows preference change: a grey box behind the island
        win.native.update_title_bar_theme = lambda: None
        # Windows otherwise paints its own grey frame around the shape: no DWM frame, rounding, border or backdrop
        for attribute, value in ((2, 1), (33, 1), (34, 0xFFFFFFFE), (38, 1)):
            number = ctypes.c_uint(value)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attribute, ctypes.byref(number), 4)
        _exstyle(win, NOACTIVATE | TOOLWINDOW, APPWINDOW)
        if shown:
            user32.ShowWindow(hwnd, 4)                     # SW_SHOWNOACTIVATE
    except Exception as e:
        print("window style:", e)


def _work_area(hwnd: int, nearest: bool = True):
    """(left, top, right, bottom) of the monitor the window is on; None if it is on no monitor and nearest is False."""
    import ctypes
    from ctypes import wintypes

    class Info(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT), ("flags", wintypes.DWORD)]

    user32 = ctypes.windll.user32
    user32.MonitorFromWindow.restype = ctypes.c_void_p
    monitor = user32.MonitorFromWindow(hwnd, 2 if nearest else 0)
    if not monitor:
        return None
    info = Info(cbSize=ctypes.sizeof(Info))
    user32.GetMonitorInfoW(ctypes.c_void_p(monitor), ctypes.byref(info))
    return info.rcWork.left, info.rcWork.top, info.rcWork.right, info.rcWork.bottom


def create_bar(webview_module, url: str, api: "SlipstreamApi", **extra):
    """The island window, the same for the standalone bar and the desktop app (shell.py)."""
    win = webview_module.create_window("Slipstream bar", url, width=W, height=H_COLLAPSED,
                                       x=max(0, (api.screen_w - W) // 2), y=TOP_GAP, frameless=True, on_top=True,
                                       transparent=False, background_color=BACKGROUND,   # shape = SetWindowRgn
                                       easy_drag=False, resizable=False, shadow=False, min_size=(W, H_COLLAPSED), **extra)
    api.win = win
    win.expose(api.move_by, api.set_island, api.set_typing, api.watch_outside, api.give_back, api.open_link, api.set_state, api.come_forward)

    def shown() -> None:
        if not api.dressed:
            api.dressed = True
            _dress(win)
            threading.Thread(target=api.watch_focus, daemon=True).start()
        _shape(win, api.size)

    win.events.shown += shown
    return win


DESKTOP_DIR = pathlib.Path(__file__).resolve().parent


def _keep_on_top(win: "webview.Window") -> None:
    """Re-assert always-on-top. Windows can drop it after a hide/show or when other apps raise themselves, which left
    the bar under the user's windows; this runs every second and costs nothing when the flag is still set."""
    try:
        import ctypes
        from ctypes import wintypes
        user32, hwnd = ctypes.windll.user32, _hwnd(win)
        if hwnd and user32.IsWindowVisible(hwnd) and not (user32.GetWindowLongW(hwnd, -20) & 0x8):     # WS_EX_TOPMOST
            user32.SetWindowPos(wintypes.HWND(hwnd), wintypes.HWND(-1), 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)    # HWND_TOPMOST, NOSIZE|NOMOVE|NOACTIVATE
    except Exception:
        pass


# Slipstream has two looks, the user's choice (Settings > Desktop and devices, or PUT /api/v1/slipstream {"style": ...}):
#   "bar"   the notification bar in the top-right corner (the default);
#   "round" a small circle in that corner, above every window; click it and it opens into the bar, close the bar and it
#           goes back to the circle. Drag the circle to move it. Both live in this one app.


class SlipstreamApi:
    def __init__(self) -> None:
        self.win: webview.Window | None = None
        self.screen_w = 1920
        self.screen_h = 1080
        self.size = (W, PILL_H)
        self.morph = 0                        # number of the newest shape animation; older ones stop
        self.outside = 0                      # number of the newest "watch for a click elsewhere"
        self.dressed = False
        self.other = None                      # the last window you used that was not the island
        self.visible = True
        self.orb = None                       # the round look: the mascot in a circle (orb.py)
        self.style = "bar"
        self.head_shown = False
        self.looking = False                  # Slipstream is taking or reading a picture of the screen
        self.tray = None
        self.companion = None
        self.cursor = brand.SystemCursor()
        self.load = brand.LoadFollower(brand.assistant)

    def command(self, name: str) -> None:                # quit / restart: only the desktop app (shell.py) acts on these
        pass

    def set_state(self, state: str) -> bool:             # called by the bar's page whenever what it is doing changes
        return brand.set_assistant_state(str(state))

    def apply_settings(self, body: dict) -> None:
        self.cursor.enable(bool(body.get("cursor_everywhere")), brand.assistant.state)
        if self.companion:
            self.companion.enable(bool(body.get("companion")))

    def save_setting(self, **values) -> None:
        try:
            req = urllib.request.Request(f"{BACKEND}/api/v1/slipstream", data=json.dumps(values).encode(), method="PUT",
                                         headers={"content-type": "application/json", **HEADERS})
            urllib.request.urlopen(req, timeout=3).read()
        except OSError as exc:
            print("setting not saved:", exc)

    def tray_menu(self) -> list:
        def quit_bar() -> None:
            self.win.destroy()
        return [("Show Slipstream bar", self.visible, lambda: self.head_click(not self.visible)),
                None,
                ("Use Slipstream cursor everywhere", self.cursor.on,
                 lambda: self.save_setting(cursor_everywhere=not self.cursor.on)),
                ("Floating companion", bool(self.companion and self.companion.enabled),
                 lambda: self.save_setting(companion=not self.companion.enabled)),
                ("Install Slipstream cursor scheme…", False, brand.install_scheme),
                None,
                ("Quit Slipstream bar", False, quit_bar)]

    def move_by(self, dx: float, dy: float = 0) -> None:
        """Free drag anywhere, across monitors, kept fully on one of them."""
        if not self.win:
            return
        import ctypes
        from ctypes import wintypes
        user32, hwnd = ctypes.windll.user32, _hwnd(self.win)
        rect = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        width, height = rect.right - rect.left, rect.bottom - rect.top
        x, y = int(rect.left + dx * width / W), int(rect.top + dy * width / W)
        user32.SetWindowPos(hwnd, 0, x, y, 0, 0, 0x0001 | 0x0004 | 0x0010)      # NOSIZE | NOZORDER | NOACTIVATE
        x, y = island.keep_inside(x, y, width, height, _work_area(hwnd))
        user32.SetWindowPos(hwnd, 0, x, y, 0, 0, 0x0001 | 0x0004 | 0x0010)

    def ensure_on_screen(self) -> None:
        """A monitor was unplugged or changed: bring the island back."""
        try:
            import ctypes
            from ctypes import wintypes
            user32, hwnd = ctypes.windll.user32, _hwnd(self.win)
            if _work_area(hwnd, nearest=False) is None:
                rect = wintypes.RECT()
                user32.GetWindowRect(hwnd, ctypes.byref(rect))
                left, top, right, _ = _work_area(hwnd)
                user32.SetWindowPos(hwnd, 0, (left + right - (rect.right - rect.left)) // 2, top + TOP_GAP, 0, 0, 0x0015)
        except Exception as e:
            print("position:", e)

    def set_island(self, width: float, height: float) -> None:
        """The page changed size: spring the visible shape to it."""
        target = island.size(width, height)
        if not self.win or target == self.size:
            return
        self.morph += 1
        threading.Thread(target=self._morph, args=(self.morph, target), daemon=True).start()

    def _morph(self, number: int, target: tuple[int, int]) -> None:
        start = self.size
        if target[1] > start[1]:
            self.win.resize(W, target[1])                  # make room first; the shape hides what is not reached yet
        for frame in island.frames(start, target) if _animations() else [target]:
            if number != self.morph:
                return
            self.size = frame
            _shape(self.win, frame)
            time.sleep(1 / 60)
        if number == self.morph:
            self.win.resize(W, target[1])
            _shape(self.win, target)

    def set_typing(self, on: bool) -> None:
        """Only while you type does the island take the keyboard."""
        if not self.win:
            return
        if on:
            import ctypes
            _exstyle(self.win, remove=NOACTIVATE)
            ctypes.windll.user32.SetForegroundWindow(_hwnd(self.win))
        else:
            _exstyle(self.win, add=NOACTIVATE)

    def watch_focus(self) -> None:
        import ctypes
        user32 = ctypes.windll.user32
        while True:
            front = user32.GetForegroundWindow()
            if front and front != _hwnd(self.win):
                self.other = front
            time.sleep(0.2)

    def give_back(self) -> None:
        """The web view takes the keyboard when clicked: hand it back to the app you were in."""
        if not self.win or not self.other:
            return
        import ctypes
        if ctypes.windll.user32.GetForegroundWindow() == _hwnd(self.win):
            ctypes.windll.user32.SetForegroundWindow(self.other)

    def watch_outside(self, on: bool) -> None:
        """While you have the island open: a click anywhere else closes it (the page never sees those clicks)."""
        self.outside += 1
        if on and self.win:
            threading.Thread(target=self._outside, args=(self.outside,), daemon=True).start()

    def _outside(self, number: int) -> None:
        import ctypes
        from ctypes import wintypes
        user32 = ctypes.windll.user32
        user32.WindowFromPoint.restype = wintypes.HWND
        user32.GetAncestor.restype = wintypes.HWND
        user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
        was_down = True                                    # the click that opened it does not count
        while number == self.outside and self.visible:
            down = bool(user32.GetAsyncKeyState(1) & 0x8000)
            if down and not was_down:
                point = wintypes.POINT()
                user32.GetCursorPos(ctypes.byref(point))
                hit = user32.WindowFromPoint(point)
                if not hit or user32.GetAncestor(hit, 2) != _hwnd(self.win):     # GA_ROOT
                    self.win.run_js("window.islandOutside?.()")
                    return
            was_down = down
            time.sleep(0.03)

    def open_link(self, url: str) -> bool:
        link = urlsplit(url)
        if link.scheme not in {"http", "https"} or not link.hostname or link.username or link.password:
            return False
        own = urlsplit(BACKEND)
        if TOKEN and (link.netloc, link.path) == (own.netloc, "/app2/"):      # our own app, opened signed in
            url = link._replace(query=f"token={TOKEN}").geturl()
        return self.open_in_browser(url)

    def open_in_browser(self, url: str) -> bool:
        """The Windows default browser, or a message saying why not (backend/app/default_browser.py)."""
        try:
            default_browser.open_url(url)
            return True
        except default_browser.BrowserError as exc:
            print("link not opened:", exc)
            if self.tray:
                self.tray.notify("Slipstream", str(exc))
            return False

    def _apply_head(self) -> None:
        """The circle shows only in the round look, and only while the bar is closed."""
        want = not self.visible and (self.style == "round" or self.looking)      # a look at the screen is never unseen
        if not self.orb or want == self.head_shown:
            return
        self.orb.show(want)
        self.head_shown = want

    def set_looking(self, on: bool) -> None:
        if on != self.looking:
            self.looking = on
            if self.orb:
                self.orb.looking = on
            self._apply_head()

    def set_style(self, style: str) -> None:
        if style == self.style:
            return
        self.style = style
        if style == "round" and self.visible:          # switching to the circle: fold the bar into it
            self.head_click(show=False)
        self._apply_head()

    def head_click(self, show: bool = True) -> None:
        """Open the bar from the circle (or fold it back), and tell Slipstream so every surface agrees."""
        self._sync_visibility(show)
        try:
            req = urllib.request.Request(f"{BACKEND}/api/v1/slipstream", data=json.dumps({"visible": show}).encode(), method="PUT",
                                         headers={"content-type": "application/json", **HEADERS})
            urllib.request.urlopen(req, timeout=3).read()
        except OSError:
            pass

    def come_forward(self) -> None:
        """The wake phrase was heard while the bar was hidden."""
        self.head_click(True)

    def _sync_visibility(self, visible: bool) -> None:
        if not self.win or self.visible == visible:
            return
        if visible:
            import ctypes
            before = ctypes.windll.user32.GetForegroundWindow()
            self.win.show()
            if before:
                ctypes.windll.user32.SetForegroundWindow(before)       # appearing never steals your typing
            _shape(self.win, self.size)
            self.win.run_js("void window.resumeSlipstream?.()")
        else:
            try:
                self.win.run_js("void window.pauseSlipstream?.()")
            finally:
                self.win.hide()
        self.visible = visible
        self._apply_head()


def _animations() -> bool:
    """Windows Settings > Accessibility > Animation effects."""
    try:
        import ctypes
        from ctypes import wintypes
        on = wintypes.BOOL(1)
        ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(on), 0)      # SPI_GETCLIENTAREAANIMATION
        return bool(on.value)
    except Exception:
        return True


def _follow_visibility(api: SlipstreamApi) -> None:
    problem = ""
    while True:
        try:
            request = urllib.request.Request(f"{BACKEND}/api/v1/slipstream/heartbeat", method="POST", headers=HEADERS)
            with urllib.request.urlopen(request, timeout=3) as response:
                body = json.load(response)
            visible = body["visible"]
            for command in body.get("commands") or []:          # the server asks this PC to do something (open a link)
                if command.get("cmd") == "open_url":
                    api.open_link(str(command.get("url") or ""))
                elif command.get("cmd") == "install_cursor_scheme":
                    threading.Thread(target=brand.install_scheme, daemon=True).start()
                else:
                    api.command(str(command.get("cmd")))
            api.apply_settings(body)
            api._sync_visibility(visible)
            api.set_style(body.get("style") or "bar")
            with urllib.request.urlopen(urllib.request.Request(f"{BACKEND}/api/v1/agents/load", headers=HEADERS), timeout=3) as r:
                load = json.load(r)
            api.load.follow(load)
            api.set_looking(bool((load.get("looking") or {}).get("active")))
        except (OSError, ValueError, KeyError):
            api.set_looking(False)                         # nobody can say it is still looking
        except Exception as exc:                           # a window error must not end this loop: the bar could never be shown again
            if problem != repr(exc):
                problem = repr(exc)
                print("bar:", problem)
        if api.win and api.visible:
            _keep_on_top(api.win)
            api.ensure_on_screen()
        time.sleep(1)


def _presence() -> None:
    """Tell Slipstream the laptop is online (queued tasks for it get offered the moment this starts)."""
    import platform
    body = json.dumps({"device": "desktop", "name": platform.node() or "Laptop"}).encode()
    while True:
        try:
            req = urllib.request.Request(f"{BACKEND}/api/v1/devices/hello", data=body, method="POST",
                                         headers={"content-type": "application/json", **HEADERS})
            urllib.request.urlopen(req, timeout=5).read()
        except Exception:
            pass
        time.sleep(20)


def _hotkey(api: SlipstreamApi) -> None:
    try:
        import keyboard
        def toggle() -> None:
            if api.win and api.visible:
                api.win.run_js("void window.talkKey?.()")
        keyboard.add_hotkey("ctrl+space", toggle)
    except Exception as e:  # global hotkeys may need extra rights on some systems; the mic button still works
        print("Ctrl+Space unavailable:", e)


def _single_instance() -> bool:
    import ctypes
    from ctypes import wintypes
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
    kernel.CreateMutexW.restype = wintypes.HANDLE
    handle = kernel.CreateMutexW(None, False, "Local\\SlipstreamBar")
    return bool(handle) and ctypes.get_last_error() != 183  # ERROR_ALREADY_EXISTS


def _start_brand(api: SlipstreamApi) -> None:
    """Tray icon, floating avatar and system cursor, all driven by the one assistant state."""
    try:
        brand.recover()
        from companion import Companion
        from tray import Tray
        api.tray = Tray(api.tray_menu)
        api.companion = Companion()
        brand.assistant.listeners += [api.tray.set_state, api.companion.set_state, api.cursor.apply]
        if api.orb:
            brand.assistant.listeners.append(api.orb.set_state)
    except Exception as exc:                      # the bar works without them
        print("tray/companion unavailable:", exc)


def _allow_mic_for_slipstream() -> None:
    """Answer WebView2's microphone question for Slipstream's own page.

    pywebview never answers WebView2's PermissionRequested event, and it runs in private mode, so an earlier
    "Allow" is not remembered. WebView2 then shows its permission prompt inside the small shaped bar, where it is
    clipped out of sight, and getUserMedia waits forever: the mic button turns on but nothing is heard
    (seen 15-18 Dec 2026). Only the backend's own origin is allowed, and only the microphone."""
    try:
        from webview.platforms import edgechromium as ec
        from Microsoft.Web.WebView2.Core import CoreWebView2PermissionKind, CoreWebView2PermissionState
    except Exception as exc:                      # another GUI backend: nothing to do
        print("mic permission hook unavailable:", exc)
        return
    own = urlsplit(BACKEND)
    original = ec.EdgeChrome.on_webview_ready

    def ready(self, sender, args):
        original(self, sender, args)
        if not args.IsSuccess:
            return

        def on_permission(_sender, e):
            u = urlsplit(str(e.Uri))
            if e.PermissionKind == CoreWebView2PermissionKind.Microphone and (u.scheme, u.netloc) == (own.scheme, own.netloc):
                e.State = CoreWebView2PermissionState.Allow
        sender.CoreWebView2.PermissionRequested += on_permission

    ec.EdgeChrome.on_webview_ready = ready


def _links_in_default_browser(api: SlipstreamApi) -> None:
    """Links on our pages that open a new window: pywebview hands them to Python's webbrowser, which may pick another browser."""
    try:
        from webview.platforms import edgechromium as ec
    except Exception as exc:                      # another GUI backend: nothing to do
        print("link hook unavailable:", exc)
        return

    def open_link(url: str) -> bool:
        scheme = urlsplit(url).scheme
        if scheme in ("mailto", "tel", "sms"):    # a message ready to send: its own Windows app
            os.startfile(url)
            return True
        return scheme in ("http", "https") and api.open_in_browser(url)
    ec.webbrowser = SimpleNamespace(open=open_link)


def main() -> None:
    if not _single_instance():
        return
    import ctypes
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("mugenkyou.Slipstream")
    api = SlipstreamApi()
    try:
        screen = next((s for s in webview.screens if s.x == 0 and s.y == 0), webview.screens[0])    # the primary one
        scale = ctypes.windll.user32.GetDpiForSystem() / 96   # sizes come in real pixels, window positions are scaled
        api.screen_w, api.screen_h = int(screen.width / scale), int(screen.height / scale)
    except Exception:
        pass
    url = f"{BACKEND}/overlay?v={int(time.time())}" + (f"&token={TOKEN}" if TOKEN else "")      # fresh each start: no stale bar
    win = create_bar(webview, url, api)
    try:
        from orb import Orb
        api.orb = Orb(lambda: api.head_click(True), diameter=58)
    except Exception as exc:                      # Pillow missing etc.: the bar still works, the round look falls back to it
        print("round look unavailable:", exc)

    def started() -> None:
        _start_brand(api)
        threading.Thread(target=_hotkey, args=(api,), daemon=True).start()
        threading.Thread(target=_presence, daemon=True).start()
        threading.Thread(target=_follow_visibility, args=(api,), daemon=True).start()

    _allow_mic_for_slipstream()
    _links_in_default_browser(api)
    try:
        webview.start(started, gui="edgechromium", icon=str(DESKTOP_DIR / "assets" / "slipstream.ico"))
    finally:
        api.cursor.close()
        if api.tray:
            api.tray.close()


if __name__ == "__main__":
    main()
