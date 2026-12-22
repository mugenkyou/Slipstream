"""Slipstream's round look, drawn natively: the mascot on a midnight disc in a see-through window (per-pixel alpha). No web page.

It stays above every window, can be dragged anywhere, and a click (without a drag) calls `on_click`.
One picture per assistant state is loaded once at start, so it costs almost nothing while it runs.
"""
from __future__ import annotations

import ctypes
import threading
from ctypes import wintypes
from PIL import Image, ImageChops, ImageDraw

from brand import ASSETS, STATES

user32 = ctypes.WinDLL("user32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

WS_POPUP = 0x80000000
WS_EX_LAYERED, WS_EX_TOPMOST, WS_EX_TOOLWINDOW, WS_EX_NOACTIVATE = 0x80000, 0x8, 0x80, 0x08000000
WM_DESTROY, WM_TIMER, WM_LBUTTONDOWN, WM_LBUTTONUP, WM_MOUSEMOVE, WM_SETCURSOR = 0x2, 0x113, 0x201, 0x202, 0x200, 0x20
WM_APP_SHOW = 0x8001
ULW_ALPHA, AC_SRC_ALPHA = 0x2, 0x1
HWND_TOPMOST = wintypes.HWND(-1)
SWP_NOSIZE, SWP_NOACTIVATE, SWP_SHOWWINDOW = 0x1, 0x10, 0x40

LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)


class WNDCLASSW(ctypes.Structure):
    _fields_ = [("style", wintypes.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int), ("cbWndExtra", ctypes.c_int),
                ("hInstance", wintypes.HINSTANCE), ("hIcon", wintypes.HICON), ("hCursor", wintypes.HANDLE),
                ("hbrBackground", wintypes.HBRUSH), ("lpszMenuName", wintypes.LPCWSTR), ("lpszClassName", wintypes.LPCWSTR)]


class BLENDFUNCTION(ctypes.Structure):
    _fields_ = [("BlendOp", ctypes.c_byte), ("BlendFlags", ctypes.c_byte), ("SourceConstantAlpha", ctypes.c_byte),
                ("AlphaFormat", ctypes.c_byte)]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG), ("biHeight", wintypes.LONG), ("biPlanes", wintypes.WORD),
                ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD), ("biSizeImage", wintypes.DWORD),
                ("biXPelsPerMeter", wintypes.LONG), ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD),
                ("biClrImportant", wintypes.DWORD)]


user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.DefWindowProcW.restype = LRESULT
user32.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD, ctypes.c_int, ctypes.c_int,
                                   ctypes.c_int, ctypes.c_int, wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID]
user32.CreateWindowExW.restype = wintypes.HWND
user32.UpdateLayeredWindow.argtypes = [wintypes.HWND, wintypes.HDC, ctypes.POINTER(wintypes.POINT), ctypes.POINTER(wintypes.SIZE),
                                       wintypes.HDC, ctypes.POINTER(wintypes.POINT), wintypes.DWORD,
                                       ctypes.POINTER(BLENDFUNCTION), wintypes.DWORD]
user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT]
user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.SetTimer.argtypes = [wintypes.HWND, ctypes.c_size_t, wintypes.UINT, wintypes.LPVOID]
user32.LoadCursorW.argtypes = [wintypes.HINSTANCE, wintypes.LPVOID]
user32.LoadCursorW.restype = wintypes.HANDLE
gdi32.CreateDIBSection.argtypes = [wintypes.HDC, ctypes.c_void_p, wintypes.UINT, ctypes.POINTER(ctypes.c_void_p), wintypes.HANDLE, wintypes.DWORD]
gdi32.CreateDIBSection.restype = wintypes.HBITMAP
gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
gdi32.SelectObject.restype = wintypes.HGDIOBJ
gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
gdi32.CreateCompatibleDC.restype = wintypes.HDC

def _icon(state: str, px: int) -> Image.Image:
    """The mascot (same artwork as the companion) on a midnight disc, so it reads on light and dark screens."""
    art = Image.open(ASSETS / "avatar" / f"avatar-{state}-256.png").convert("RGBA")
    icon = Image.new("RGBA", art.size, (0, 0, 0, 0))
    ImageDraw.Draw(icon).ellipse([0, 0, 255, 255], fill=(10, 14, 36, 255))
    icon.alpha_composite(art.crop((30, 34, 234, 238)).resize(art.size, Image.LANCZOS))      # crop the art's padding
    disc = Image.new("L", (1024, 1024), 0)
    ImageDraw.Draw(disc).ellipse([0, 0, 1023, 1023], fill=255)
    icon.putalpha(disc.resize(art.size, Image.LANCZOS))
    return icon.resize((px, px), Image.LANCZOS)


def _ringed(icon: Image.Image) -> Image.Image:
    """The same circle with the blue ring that means "looking at your screen" (the bar shows the same light)."""
    px, out = icon.width, icon.copy()
    ring = Image.new("RGBA", (px * 4, px * 4), (56, 198, 255, 0))
    ImageDraw.Draw(ring).ellipse([2, 2, px * 4 - 3, px * 4 - 3], outline=(56, 198, 255, 255), width=round(px * 0.28))
    out.alpha_composite(ring.resize((px, px), Image.LANCZOS))
    return out


def _premultiplied_bgra(img: Image.Image) -> bytes:
    r, g, b, a = img.split()
    r, g, b = (ImageChops.multiply(ch, a) for ch in (r, g, b))
    return Image.merge("RGBA", (b, g, r, a)).tobytes()


class Orb:
    def __init__(self, on_click, diameter: int = 56) -> None:
        self.on_click = on_click
        self.diameter = diameter
        self.hwnd = None
        self.visible = False
        self.state = "idle"
        self.looking = False
        self._ready = threading.Event()
        self._down = None
        self._moved = False
        self._pos = None
        threading.Thread(target=self._run, name="slipstream-orb", daemon=True).start()
        self._ready.wait(15)

    # ---- called from any thread ----
    def show(self, visible: bool) -> None:
        if self.hwnd and visible != self.visible:
            self.visible = visible
            user32.PostMessageW(self.hwnd, WM_APP_SHOW, 1 if visible else 0, 0)

    def set_state(self, state: str) -> None:              # painted by the orb's own timer
        self.state = state

    # ---- the orb's own thread ----
    def _run(self) -> None:
        try:
            user32.SetThreadDpiAwarenessContext(wintypes.HANDLE(-4))    # real pixels: a crisp edge on scaled screens
        except Exception:
            pass
        dpi = user32.GetDpiForSystem() or 96
        scale = dpi / 96
        self.px = round(self.diameter * scale)
        icons = {s: _icon(s, self.px) for s in STATES}
        self._frames = {(s, look): _premultiplied_bgra(_ringed(i) if look else i) for s, i in icons.items() for look in (False, True)}

        self._proc = WNDPROC(self._wndproc)
        hinst = kernel32.GetModuleHandleW(None)
        wc = WNDCLASSW(lpfnWndProc=self._proc, hInstance=hinst, lpszClassName="SlipstreamOrb",
                       hCursor=user32.LoadCursorW(None, ctypes.c_void_p(32649)))          # the hand cursor
        user32.RegisterClassW(ctypes.byref(wc))
        work = wintypes.RECT()
        user32.SystemParametersInfoW(0x30, 0, ctypes.byref(work), 0)                     # SPI_GETWORKAREA
        gap = round(14 * scale)
        x = work.right - self.px - gap
        y = work.top + round(58 * scale)                                              # just under title bars: never over the close button
        self._pos = [x, y]
        self.hwnd = user32.CreateWindowExW(WS_EX_LAYERED | WS_EX_TOPMOST | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE, "SlipstreamOrb", "Slipstream orb",
                                           WS_POPUP, x, y, self.px, self.px, None, None, hinst, None)
        self._dc = gdi32.CreateCompatibleDC(None)
        bmi = BITMAPINFOHEADER(biSize=ctypes.sizeof(BITMAPINFOHEADER), biWidth=self.px, biHeight=-self.px, biPlanes=1, biBitCount=32)
        self._bits = ctypes.c_void_p()
        self._bmp = gdi32.CreateDIBSection(self._dc, ctypes.byref(bmi), 0, ctypes.byref(self._bits), None, 0)
        gdi32.SelectObject(self._dc, self._bmp)
        self._paint()
        user32.SetTimer(self.hwnd, 1, 50, None)
        self._ready.set()
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))

    def _paint(self) -> None:
        data = self._frames[self.state, self.looking]
        ctypes.memmove(self._bits, data, len(data))
        size = wintypes.SIZE(self.px, self.px)
        src = wintypes.POINT(0, 0)
        dst = wintypes.POINT(*self._pos)
        blend = BLENDFUNCTION(0, 0, 255, AC_SRC_ALPHA)
        user32.UpdateLayeredWindow(self.hwnd, None, ctypes.byref(dst), ctypes.byref(size), self._dc, ctypes.byref(src), 0,
                                   ctypes.byref(blend), ULW_ALPHA)

    def _wndproc(self, hwnd, msg, wparam, lparam):
        if msg == WM_TIMER:
            if self.visible:
                self._paint()
                if not (user32.GetWindowLongW(hwnd, -20) & WS_EX_TOPMOST):
                    user32.SetWindowPos(hwnd, HWND_TOPMOST, 0, 0, 0, 0, 0x3 | SWP_NOACTIVATE)
            return 0
        if msg == WM_APP_SHOW:
            if wparam:
                self._paint()
                user32.SetWindowPos(hwnd, HWND_TOPMOST, self._pos[0], self._pos[1], 0, 0, SWP_NOSIZE | SWP_NOACTIVATE | SWP_SHOWWINDOW)
            else:
                user32.ShowWindow(hwnd, 0)
            return 0
        if msg == WM_LBUTTONDOWN:
            pt = wintypes.POINT()
            user32.GetCursorPos(ctypes.byref(pt))
            self._down = (pt.x, pt.y, self._pos[0], self._pos[1])
            self._moved = False
            user32.SetCapture(hwnd)
            return 0
        if msg == WM_MOUSEMOVE and self._down:
            pt = wintypes.POINT()
            user32.GetCursorPos(ctypes.byref(pt))
            dx, dy = pt.x - self._down[0], pt.y - self._down[1]
            if self._moved or abs(dx) + abs(dy) > 4:
                self._moved = True
                self._pos = [self._down[2] + dx, self._down[3] + dy]
                user32.SetWindowPos(hwnd, HWND_TOPMOST, self._pos[0], self._pos[1], 0, 0, SWP_NOSIZE | SWP_NOACTIVATE)
            return 0
        if msg == WM_LBUTTONUP:
            user32.ReleaseCapture()
            clicked = self._down and not self._moved
            self._down = None
            if clicked:
                threading.Thread(target=self.on_click, daemon=True).start()
            return 0
        if msg == WM_DESTROY:
            user32.PostQuitMessage(0)
            return 0
        return user32.DefWindowProcW(hwnd, msg, wparam, lparam)


if __name__ == "__main__":                        # try it alone: python desktop/orb.py
    import time
    o = Orb(lambda: print("clicked"))
    o.show(True)
    time.sleep(60)
