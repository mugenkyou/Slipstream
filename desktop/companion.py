"""The floating companion: the transparent avatar following the mouse, click-through and always on top.

shortcut: shows the brand's static PNGs (a layered window can't play SMIL); use a WebView window if the rings must move."""
from __future__ import annotations

import ctypes
import threading
import time
from ctypes import wintypes

from PIL import Image

from brand import ASSETS, STATES, animations_on
from orb import (BITMAPINFOHEADER, BLENDFUNCTION, WNDCLASSW, WNDPROC, _premultiplied_bgra, gdi32, kernel32, user32)

TIP = (0.316, 0.248)            # the character's tip, as a fraction of the avatar image
GAP = 18                        # px (at 100 %) between the real pointer and that tip, down and right
FADE = 0.15
EX_STYLE = 0x80000 | 0x20 | 0x8 | 0x80 | 0x08000000        # LAYERED | TRANSPARENT | TOPMOST | TOOLWINDOW | NOACTIVATE


def window_pos(cursor: tuple[float, float], px: int, scale: float) -> tuple[int, int]:
    return (round(cursor[0] + GAP * scale - TIP[0] * px), round(cursor[1] + GAP * scale - TIP[1] * px))


class Companion:
    def __init__(self) -> None:
        self.state = "idle"
        self.enabled = False
        self.hwnd = None
        self._ready = threading.Event()
        threading.Thread(target=self._run, name="slipstream-companion", daemon=True).start()
        self._ready.wait(10)

    def set_state(self, state: str) -> None:
        self.state = state

    def enable(self, on: bool) -> None:
        self.enabled = on

    def _run(self) -> None:
        try:
            user32.SetThreadDpiAwarenessContext(wintypes.HANDLE(-4))
        except Exception:
            pass
        self.scale = (user32.GetDpiForSystem() or 96) / 96
        size = 256 if self.scale >= 1.75 else 128                    # the artwork's own sizes: never resampled
        self.frames = {}
        for state in STATES:
            image = Image.open(ASSETS / "avatar" / f"avatar-{state}-{size}.png").convert("RGBA")
            self.px = image.width
            self.frames[state] = Image.frombytes("RGBA", image.size, _premultiplied_bgra(image))
        self._proc = WNDPROC(self._wndproc)
        hinst = kernel32.GetModuleHandleW(None)
        wc = WNDCLASSW(lpfnWndProc=self._proc, hInstance=hinst, lpszClassName="SlipstreamCompanion")
        user32.RegisterClassW(ctypes.byref(wc))
        self.hwnd = user32.CreateWindowExW(EX_STYLE, "SlipstreamCompanion", "Slipstream companion", 0x80000000,
                                           0, 0, self.px, self.px, None, None, hinst, None)
        self._dc = gdi32.CreateCompatibleDC(None)
        bmi = BITMAPINFOHEADER(biSize=ctypes.sizeof(BITMAPINFOHEADER), biWidth=self.px, biHeight=-self.px, biPlanes=1, biBitCount=32)
        self._bits = ctypes.c_void_p()
        self._bmp = gdi32.CreateDIBSection(self._dc, ctypes.byref(bmi), 0, ctypes.byref(self._bits), None, 0)
        gdi32.SelectObject(self._dc, self._bmp)
        self._shown = False
        self._pos = None
        self._drawn = None                  # the state on screen
        self._image = self._from = None
        self._since = 0.0
        user32.SetTimer(self.hwnd, 1, 16, None)
        self._ready.set()
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))

    def _tick(self) -> None:
        # hidden while working: it must not appear in the screenshots or under the clicks of desktop control
        want = self.enabled and self.state != "working"
        if not want:
            if self._shown:
                user32.ShowWindow(self.hwnd, 0)
                self._shown, self._pos = False, None
            return
        point = wintypes.POINT()
        user32.GetCursorPos(ctypes.byref(point))
        target = window_pos((point.x, point.y), self.px, self.scale)
        ease = 0.2 if animations_on() else 1.0
        self._pos = target if self._pos is None else (self._pos[0] + (target[0] - self._pos[0]) * ease,
                                                      self._pos[1] + (target[1] - self._pos[1]) * ease)
        if self.state != self._drawn:
            self._from, self._drawn, self._since = self._image, self.state, time.monotonic()
        image = self.frames[self._drawn]
        part = (time.monotonic() - self._since) / FADE
        if self._from is not None and part < 1 and animations_on():
            image = Image.blend(self._from, image, part)
        self._image = image
        data = image.tobytes()
        ctypes.memmove(self._bits, data, len(data))
        size, source = wintypes.SIZE(self.px, self.px), wintypes.POINT(0, 0)
        where = wintypes.POINT(round(self._pos[0]), round(self._pos[1]))
        blend = BLENDFUNCTION(0, 0, 255, 1)
        user32.UpdateLayeredWindow(self.hwnd, None, ctypes.byref(where), ctypes.byref(size), self._dc, ctypes.byref(source),
                                   0, ctypes.byref(blend), 2)
        if not self._shown:
            user32.ShowWindow(self.hwnd, 4)                          # SW_SHOWNOACTIVATE
            self._shown = True

    def _wndproc(self, hwnd, msg, wparam, lparam):
        if msg == 0x0113:                                            # WM_TIMER
            self._tick()
            return 0
        return user32.DefWindowProcW(hwnd, msg, wparam, lparam)
