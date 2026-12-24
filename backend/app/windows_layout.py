"""Open windows and arrange them in an exact grid on Windows: "open 4 browsers" -> four windows in quarters.

Plain code, no model and no mouse: Windows says which browser is the default, N new windows are started with
--new-window, the new top-level windows are found by process image, and each is placed with SetWindowPos on the
monitor's work area (so the taskbar stays visible). Windows 11's invisible resize border is compensated, so the
windows meet edge to edge."""
from __future__ import annotations

import ctypes
import math
import os
import shutil
import subprocess
import threading
import time
from ctypes import wintypes

from . import default_browser, redact
from .pc import control

BROWSERS = {   # a browser the user names -> exe name and usual install paths (the default one: default_browser.py)
    "ChromeHTML": ("chrome.exe", [r"%ProgramFiles%\Google\Chrome\Application\chrome.exe",
                                  r"%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe",
                                  r"%LocalAppData%\Google\Chrome\Application\chrome.exe"]),
    "BraveHTML": ("brave.exe", [r"%ProgramFiles%\BraveSoftware\Brave-Browser\Application\brave.exe",
                                r"%LocalAppData%\BraveSoftware\Brave-Browser\Application\brave.exe"]),
    "MSEdgeHTM": ("msedge.exe", [r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe",
                                 r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe"]),
    "FirefoxURL": ("firefox.exe", [r"%ProgramFiles%\Mozilla Firefox\firefox.exe"]),
}
NAMES = {"chrome": "ChromeHTML", "google chrome": "ChromeHTML", "brave": "BraveHTML", "edge": "MSEdgeHTM",
         "microsoft edge": "MSEdgeHTM", "firefox": "FirefoxURL"}


USER_DATA = {"chrome.exe": r"%LocalAppData%\Google\Chrome\User Data",
             "brave.exe": r"%LocalAppData%\BraveSoftware\Brave-Browser\User Data",
             "msedge.exe": r"%LocalAppData%\Microsoft\Edge\User Data"}


def last_profile(exe: str) -> str | None:
    """The Chromium profile the user last used (so new windows open signed in, and no 'Who's using?' picker)."""
    base = USER_DATA.get(exe.lower())
    if not base:
        return None
    try:
        import json
        state = json.load(open(os.path.join(os.path.expandvars(base), "Local State"), encoding="utf-8"))
        return state.get("profile", {}).get("last_used") or "Default"
    except Exception:
        return None


def available() -> bool:
    return os.name == "nt"


def browser_exe(name: str = "") -> str | None:
    """Full path of the named browser, or of the default browser when name is empty (None when there is no usable one)."""
    if not name:
        try:
            return default_browser.executable()
        except default_browser.BrowserError:
            return None
    progid = NAMES.get(name.strip().lower(), "")
    for prefix, (exe, paths) in BROWSERS.items():
        if progid == prefix:
            for p in paths:
                full = os.path.expandvars(p)
                if os.path.isfile(full):
                    return full
            return shutil.which(exe)
    return None


# ---- Win32 ----
_user32 = ctypes.WinDLL("user32", use_last_error=True) if os.name == "nt" else None
_dwm = ctypes.WinDLL("dwmapi") if os.name == "nt" else None
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True) if os.name == "nt" else None
SW_RESTORE, SWP_NOZORDER, SWP_SHOWWINDOW = 9, 0x0004, 0x0040
DWMWA_EXTENDED_FRAME_BOUNDS = 9


def _exe_of(hwnd) -> str:
    pid = wintypes.DWORD()
    _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    h = _kernel32.OpenProcess(0x1000, False, pid.value)          # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(1024)
        size = wintypes.DWORD(1024)
        _kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size))
        return os.path.basename(buf.value).lower()
    finally:
        _kernel32.CloseHandle(h)


def windows_of(exe: str) -> list[int]:
    """Visible, titled, top-level windows of a process image name (e.g. chrome.exe), in Z-order (front first)."""
    found: list[int] = []
    if not _user32:
        return found

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(hwnd, _):
        if (_user32.IsWindowVisible(hwnd) and _user32.GetWindowTextLengthW(hwnd) > 0
                and not _user32.GetWindow(hwnd, 4)                 # GW_OWNER: skip popups and dialogs
                and _exe_of(hwnd) == exe.lower()):
            found.append(hwnd)
        return True
    _user32.EnumWindows(cb, 0)
    return found


def _work_area() -> tuple[int, int, int, int]:
    r = wintypes.RECT()
    ctypes.windll.user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(r), 0)      # SPI_GETWORKAREA, primary monitor
    return r.left, r.top, r.right, r.bottom


def onto_main_screen(hwnd: int, margin: int = 24) -> bool:
    """Keep a small app window (Calculator) visible on the main screen, in its bottom-right corner, at its own size
    (18 Dec: Calculator reopened where it was last, on the external monitor, so the demo never showed it)."""
    if not _user32 or not hwnd:
        return False
    old = None
    try:
        old = _user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))
    except Exception:
        pass
    try:
        if _user32.IsIconic(hwnd):
            _user32.ShowWindow(hwnd, SW_RESTORE)
        left, top, right, bottom = _work_area()
        r = wintypes.RECT()
        _user32.GetWindowRect(hwnd, ctypes.byref(r))
        w, h = 280, 410                                   # hardcoded: half the old 560x820 (user, 18 Dec); Windows keeps it at Calculator's minimum if smaller
        _user32.SetWindowPos(hwnd, None, right - w - margin, bottom - h - margin, w, h, SWP_NOZORDER | SWP_SHOWWINDOW)
        time.sleep(0.15)
        _user32.GetWindowRect(hwnd, ctypes.byref(r))          # the app may refuse to be that small: use its real size
        aw, ah = r.right - r.left, r.bottom - r.top
        return bool(_user32.SetWindowPos(hwnd, None, right - aw - margin, max(top, bottom - ah - margin), aw, ah,
                                         SWP_NOZORDER | SWP_SHOWWINDOW))
    finally:
        if old:
            _user32.SetThreadDpiAwarenessContext(old)


def _border(hwnd) -> tuple[int, int, int, int]:
    """Invisible border widths (left, top, right, bottom) between GetWindowRect and what is drawn."""
    outer, inner = wintypes.RECT(), wintypes.RECT()
    _user32.GetWindowRect(hwnd, ctypes.byref(outer))
    if _dwm.DwmGetWindowAttribute(hwnd, DWMWA_EXTENDED_FRAME_BOUNDS, ctypes.byref(inner), ctypes.sizeof(inner)) != 0:
        return 0, 0, 0, 0
    return inner.left - outer.left, inner.top - outer.top, outer.right - inner.right, outer.bottom - inner.bottom


def grid(n: int) -> tuple[int, int]:
    """(columns, rows): 1 -> 1x1, 2 -> 2x1, 3-4 -> 2x2 (quarters: top left, top right, bottom left, bottom right), 5-6 -> 3x2."""
    if n <= 2:
        return max(n, 1), 1
    if n <= 4:
        return 2, 2
    cols = math.ceil(math.sqrt(n))
    return cols, math.ceil(n / cols)


def tile(hwnds: list[int]) -> list[dict]:
    """Place the windows in a grid filling the primary monitor's work area, left to right, top to bottom."""
    old = None
    try:
        old = _user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))   # per-monitor v2: real pixels
    except Exception:
        pass
    try:
        left, top, right, bottom = _work_area()
        cols, rows = grid(len(hwnds))
        w, h = (right - left) // cols, (bottom - top) // rows
        placed = []
        for i, hwnd in enumerate(hwnds):
            c, r = i % cols, i // cols
            _user32.ShowWindow(hwnd, SW_RESTORE)
            x, y = left + c * w, top + r * h
            bl, bt, br, bb = _border(hwnd)
            _user32.SetWindowPos(hwnd, None, x - bl, y - bt, w + bl + br, h + bt + bb, SWP_NOZORDER | SWP_SHOWWINDOW)
            placed.append({"x": x, "y": y, "w": w, "h": h})
        return placed
    finally:
        if old:
            _user32.SetThreadDpiAwarenessContext(old)


LAST_TILED: list[int] = []                       # the windows of the last grid, left to right, top to bottom


def cell_window(index: int) -> int:
    """The window in grid cell `index` of the last grid, if it is still open."""
    if 0 <= index < len(LAST_TILED) and _user32.IsWindow(LAST_TILED[index]):
        return LAST_TILED[index]
    return 0


def navigate(hwnd: int, target: str) -> bool:
    """Show a site (or search for words) in an open browser window: focus it, Ctrl+L, type, Enter."""
    if redact.looks_secret(target):              # never put a key or password into an address bar
        return False
    with control.drive():
        return _navigate(hwnd, target)


def _navigate(hwnd: int, target: str) -> bool:
    from . import win_input
    if not win_input.focus(hwnd):
        return False
    win_input.key("ctrl", "l")
    time.sleep(0.08)
    before = win_input.title(hwnd)
    win_input.type_text(target + "\n")
    # The keys are queued, not yet typed: hold this window in front until the browser has taken the address (its title
    # changes) so the next step cannot pull focus away mid-address (18 Dec: a click on YouTube cut the Maps route off
    # after "https://www." and Brave autocompleted it to a YouTube link).
    time.sleep(0.25 + 0.006 * len(target))
    end = time.monotonic() + 2.5
    while time.monotonic() < end and win_input.title(hwnd) == before:
        time.sleep(0.05)
    return True


def open_tiled(count: int, urls: list[str] | None = None, browser: str = "", timeout: float = 12.0, reuse: bool = True) -> dict:
    """Open `count` new browser windows (each with a URL if given) and tile them. Returns what happened."""
    count = max(1, min(int(count), 9))
    exe_path = browser_exe(browser)
    if not exe_path:
        if not browser:
            try:
                default_browser.executable()
            except default_browser.BrowserError as exc:
                return {"status": "failed", "error": str(exc)}
        return {"status": "failed", "error": f"Couldn't find the {browser} browser on this PC."}
    exe = os.path.basename(exe_path).lower()
    before = set(windows_of(exe))
    urls = list(urls or [])[:count]              # by position (left to right, top to bottom); "" = a new tab
    profile = last_profile(exe)
    t0 = time.monotonic()
    order: list[int] = []                        # windows in the order they appeared
    reused: dict[int, int] = {}
    for i, u in enumerate(urls):
        h = existing_window(u, exclude=tuple(reused.values()), exe=exe) if u and reuse else 0
        if h:
            reused[i] = h
    for i in range(count):
        if i in reused:
            order.append(reused[i])
            continue
        args = [exe_path, "--new-window"] + ([f"--profile-directory={profile}"] if profile else []) \
            + ([urls[i]] if i < len(urls) and urls[i] else [])        # no URL: the browser's new-tab page
        subprocess.Popen(args, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        wait_until = time.monotonic() + (6.0 if i == 0 else 3.0)
        while time.monotonic() < wait_until:     # one window at a time, so window i is the i-th grid cell
            new = [h for h in windows_of(exe) if h not in before and h not in order]
            if new:
                order += new[:1]
                if i == 0 and not before:
                    time.sleep(2.0)              # the browser was not running: let it finish starting, or the next
                                                 # "new window" lands as a tab in this one (18 Dec)
                break
            time.sleep(0.05)
    deadline = time.monotonic() + timeout
    while len(order) < count and time.monotonic() < deadline:
        time.sleep(0.1)
        order += [h for h in windows_of(exe) if h not in before and h not in order]
    if not order:
        return {"status": "failed", "error": "The browser started but no new window appeared in time."}
    order = order[:count]
    LAST_TILED[:] = order
    tile(order)
    time.sleep(0.5)                              # Chromium resizes itself once just after opening: place again after that
    tile(order)
    return {"status": "arranged", "browser": exe.replace(".exe", ""), "windows": len(order), "requested": count,
            "layout": "{} x {}".format(*grid(len(order))), "seconds": round(time.monotonic() - t0, 1)}


def tile_existing(app: str = "", count: int = 0) -> dict:
    """Tile the open windows of an app (default: the default browser), front-most first."""
    exe_path = browser_exe(app) if (not app or app.lower() in NAMES) else None
    exe = os.path.basename(exe_path).lower() if exe_path else (app.lower() if app.lower().endswith(".exe") else app.lower() + ".exe")
    hs = windows_of(exe)
    if count:
        hs = hs[:count]
    if not hs:
        return {"status": "failed", "error": f"No open {exe.replace('.exe', '')} windows to arrange."}
    tile(hs[:9])
    return {"status": "arranged", "app": exe.replace(".exe", ""), "windows": min(len(hs), 9), "layout": "{} x {}".format(*grid(min(len(hs), 9)))}



# ---- find and move any open window by (part of) its title: "move YouTube to the top right" -------------------------
# WINFUNCTYPE exists only on Windows, and this module must import everywhere (the server also runs on Linux)
_ENUM = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM) if os.name == "nt" else None
TITLE_HINT = {"premiere": "premiere", "premiere pro": "premiere", "vs code": "visual studio code", "code": "visual studio code",
              "browser": " - ", "explorer": "file explorer", "files": "file explorer", "maps": "maps", "google maps": "maps"}


def visible_windows() -> list[tuple[int, str]]:
    """[(hwnd, title)] of the visible top-level windows, front-most first. Always empty off Windows."""
    out: list[tuple[int, str]] = []
    if not _user32:
        return out

    def cb(hwnd, _):
        cloaked = wintypes.DWORD()          # a Store app's hidden inner window has the same title and cannot be focused
        _dwm.DwmGetWindowAttribute(wintypes.HWND(hwnd), 14, ctypes.byref(cloaked), 4)
        if _user32.IsWindowVisible(hwnd) and not _user32.IsIconic(hwnd) and not cloaked.value:
            n = _user32.GetWindowTextLengthW(hwnd)
            if n:
                buf = ctypes.create_unicode_buffer(n + 1)
                _user32.GetWindowTextW(hwnd, buf, n + 1)
                out.append((hwnd, buf.value))
        return True
    _user32.EnumWindows(_ENUM(cb), 0)
    return out


def find_by_title(name: str, timeout: float = 0.0, exclude: tuple = ()) -> int:
    """The front-most visible window whose title contains `name` (case-insensitive); waits up to `timeout` s for it to appear."""
    key = TITLE_HINT.get(name.strip().lower(), name.strip().lower())
    end = time.monotonic() + timeout
    while True:
        for hwnd, title in visible_windows():
            if hwnd not in exclude and key in title.lower() and title.strip().lower() not in ("slipstream", "program manager"):
                return hwnd
        if time.monotonic() >= end:
            return 0
        time.sleep(0.1)


REGIONS = {"top left": (0, 0, 2, 2), "top right": (1, 0, 2, 2), "bottom left": (0, 1, 2, 2), "bottom right": (1, 1, 2, 2),
           "left": (0, 0, 2, 1), "right": (1, 0, 2, 1), "top": (0, 0, 1, 2), "bottom": (0, 1, 1, 2), "full": (0, 0, 1, 1)}


def region_of(text: str) -> str:
    """'the right top corner' -> 'top right'; 'left side' -> 'left'; '' when no place is named."""
    import re
    t = text.lower()
    m = re.search(r"\b(top|upper|bottom|lower)[\s-]+(left|right)\b|\b(left|right)[\s-]+(top|upper|bottom|lower)\b", t)
    if m:
        v = next(x for x in (m.group(1), m.group(4)) if x)
        h = next(x for x in (m.group(2), m.group(3)) if x)
        return f"{'top' if v in ('top', 'upper') else 'bottom'} {h}"
    if re.search(r"\b(?:full ?screen|maximi[sz]e|whole screen|entire screen|full)\b", t):
        return "full"
    for word, region in (("left", "left"), ("right", "right"), ("top", "top"), ("upper", "top"), ("bottom", "bottom"), ("lower", "bottom")):
        if re.search(rf"\b{word}\b", t):
            return region
    return ""


def place(hwnd: int, region: str) -> bool:
    if region not in REGIONS or not hwnd or not _user32.IsWindow(hwnd):
        return False
    c, r, cols, rows = REGIONS[region]
    old = None
    try:
        old = _user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))
    except Exception:
        pass
    try:
        left, top, right, bottom = _work_area()
        w, h = (right - left) // cols, (bottom - top) // rows
        _user32.ShowWindow(hwnd, SW_RESTORE)
        x, y = left + c * w, top + r * h
        bl, bt, br, bb = _border(hwnd)
        _user32.SetWindowPos(hwnd, None, x - bl, y - bt, w + bl + br, h + bt + bb, SWP_NOZORDER | SWP_SHOWWINDOW)
        return True
    finally:
        if old:
            _user32.SetThreadDpiAwarenessContext(old)



def _region_at(cx: int, cy: int) -> str:
    left, top, right, bottom = _work_area()
    return f"{'top' if cy < (top + bottom) // 2 else 'bottom'} {'left' if cx < (left + right) // 2 else 'right'}"


def _centre(hwnd: int) -> tuple[int, int]:
    r = wintypes.RECT()
    _user32.GetWindowRect(hwnd, ctypes.byref(r))
    return (r.left + r.right) // 2, (r.top + r.bottom) // 2


def move_to(hwnd: int, region: str) -> bool:
    """Place a window; if one of the arranged windows already sits in that quarter, it takes this window's old quarter."""
    if region in ("top left", "top right", "bottom left", "bottom right"):
        old = _region_at(*_centre(hwnd))
        for other in list(LAST_TILED):
            if other != hwnd and _user32.IsWindow(other) and _region_at(*_centre(other)) == region and old != region:
                place(other, old)
    return place(hwnd, region)


# ---- reuse: a site that is already open is brought to the front, never opened a second time ----
_BROWSER_TITLES = (" - brave", " - google chrome", " - microsoft edge", " - mozilla firefox", " - opera", " - vivaldi", " - arc", " - comet")
_SITE_NAME = {"youtube.com": "youtube", "youtu.be": "youtube", "github.com": "github", "maps.google.com": "google maps",
              "mail.google.com": "gmail", "web.whatsapp.com": "whatsapp", "chatgpt.com": "chatgpt", "x.com": " / x",
              "linkedin.com": "linkedin", "instagram.com": "instagram", "amazon.in": "amazon", "flipkart.com": "flipkart",
              "open.spotify.com": "spotify", "calendar.google.com": "google calendar"}


def _title_hints(url: str) -> list[str]:
    """Words the browser tab title will contain for this URL, e.g. ['varun mayya', 'youtube']."""
    from urllib.parse import parse_qs, unquote_plus, urlsplit
    u = urlsplit(url if "://" in url else "https://" + url)
    host = (u.hostname or "").removeprefix("www.")
    path = u.path or "/"
    q = parse_qs(u.query)
    query = (q.get("search_query") or q.get("q") or q.get("k") or [""])[0]
    if host == "google.com" and path.startswith("/maps"):
        host = "maps.google.com"
        parts = [unquote_plus(p) for p in path.split("/")[2:] if p]
        if parts and parts[0] == "dir" and len(parts) >= 3:
            query = parts[1]                                  # "Bangalore to Faridkot - Google Maps"
        elif parts and parts[0] == "search" and len(parts) >= 2:
            query = parts[1]
    if host == "google.com" and path.startswith("/search"):
        name = "google search"
    else:
        name = _SITE_NAME.get(host, host.split(".")[0] if host else "")
    if host == "github.com" and path.strip("/") and not query:
        return [path.strip("/").lower(), "github"]            # "GitHub - mugenkyou/Slipstream: ..."
    if host == "open.spotify.com" and "/search/" in path:
        query = unquote_plus(path.split("/search/", 1)[1])
    return [h for h in (query.strip().lower(), name) if h]


def browser_windows(exe: str = "") -> list[tuple[int, str]]:
    """The visible windows of one browser: the default one unless `exe` (an exe name) is given. A site that is open in another
    browser is not "already open": bringing that window up would show the wrong browser."""
    exe = exe or os.path.basename(browser_exe() or "").lower()
    return [(hwnd, title) for hwnd, title in visible_windows() if exe and _exe_of(hwnd) == exe]


def browser_titles() -> dict[int, str]:
    return dict(browser_windows()) if available() else {}


def show_browser(before: dict[int, str], exe: str = "", timeout: float = 6.0) -> None:
    """A link was just handed to the browser: put the window that took it in front. Windows does not let a background service
    do that by itself, so the page could open behind everything. `before` is browser_titles() from before."""
    if available():
        threading.Thread(target=_show_browser, args=(before, exe, timeout), name="show-browser", daemon=True).start()


def _show_browser(before: dict[int, str], exe: str, timeout: float) -> None:
    from . import win_input
    end, now = time.monotonic() + timeout, []
    while time.monotonic() < end:
        now = browser_windows(exe)
        taken = next((h for h, title in now if before.get(h) != title), 0)      # new, restored, or its tab changed
        if taken:
            win_input.focus(taken)
            return
        time.sleep(0.15)
    if not exe and now:                                                         # the same page again: the front-most window
        win_input.focus(now[0][0])


def existing_window(url: str, exclude: tuple = (), exe: str = "") -> int:
    """A window of the default browser (or of `exe`) already showing this page (or this search), else 0."""
    hints = _title_hints(url)
    if not hints:
        return 0
    for hwnd, title in browser_windows(exe):
        t = title.lower()
        if hwnd in exclude or not t.endswith(_BROWSER_TITLES) and " - brave" not in t:
            continue
        if all(h in t for h in hints):
            return hwnd
    return 0


def bring_front(hwnd: int) -> None:
    if not _user32 or not hwnd:
        return
    if _user32.IsIconic(hwnd):
        _user32.ShowWindow(hwnd, 9)                               # SW_RESTORE
    _user32.SetForegroundWindow(hwnd)


# ---- the window the user is looking at: minimize, maximize, snap, other monitor. Each is checked, never assumed ------
def region_rect(area: tuple, region: str) -> tuple[int, int, int, int]:
    """(x, y, w, h) of a REGIONS cell inside a work area (left, top, right, bottom). Monitors left of or above the main one
    have negative coordinates."""
    left, top, right, bottom = area
    c, r, cols, rows = REGIONS[region]
    w, h = (right - left) // cols, (bottom - top) // rows
    return left + c * w, top + r * h, w, h


def carried_rect(rect: tuple, src: tuple, dst: tuple) -> tuple[int, int, int, int]:
    """The same relative place and size on another monitor's work area, never larger than it."""
    x, y, w, h = rect
    sw, sh, dw, dh = src[2] - src[0], src[3] - src[1], dst[2] - dst[0], dst[3] - dst[1]
    nw, nh = min(dw, w * dw // sw), min(dh, h * dh // sh)
    nx = dst[0] + max(0, min((x - src[0]) * dw // sw, dw - nw))
    ny = dst[1] + max(0, min((y - src[1]) * dh // sh, dh - nh))
    return nx, ny, nw, nh


def monitors() -> list[tuple[int, int, int, int]]:
    """Work areas of all monitors, left to right. Empty off Windows."""
    if not _user32:
        return []
    out: list[tuple[int, int, int, int]] = []
    proc = ctypes.WINFUNCTYPE(wintypes.BOOL, ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(wintypes.RECT), wintypes.LPARAM)

    def cb(monitor, _dc, _rect, _):
        out.append(_monitor_work(monitor))
        return True
    _user32.EnumDisplayMonitors(None, None, proc(cb), 0)
    return sorted(out)


class _MonitorInfo(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]


def _monitor_work(monitor) -> tuple[int, int, int, int]:
    info = _MonitorInfo(cbSize=ctypes.sizeof(_MonitorInfo))
    _user32.GetMonitorInfoW(ctypes.c_void_p(monitor), ctypes.byref(info))
    r = info.rcWork
    return r.left, r.top, r.right, r.bottom


def _area_of(hwnd) -> tuple[int, int, int, int]:
    _user32.MonitorFromWindow.restype = ctypes.c_void_p
    return _monitor_work(_user32.MonitorFromWindow(hwnd, 2))          # MONITOR_DEFAULTTONEAREST


def _visible_rect(hwnd) -> tuple[int, int, int, int]:
    r = wintypes.RECT()
    _user32.GetWindowRect(hwnd, ctypes.byref(r))
    bl, bt, br, bb = _border(hwnd)
    return r.left + bl, r.top + bt, r.right - r.left - bl - br, r.bottom - r.top - bt - bb


def _set_visible_rect(hwnd, x: int, y: int, w: int, h: int) -> None:
    bl, bt, br, bb = _border(hwnd)
    _user32.SetWindowPos(hwnd, None, x - bl, y - bt, w + bl + br, h + bt + bb, SWP_NOZORDER | SWP_SHOWWINDOW)


_minimized: list[int] = []           # what "restore the window" brings back after "minimize"


def window_action(hwnd: int, verb: str, *, restore_recent: bool = False) -> bool:
    """verb: minimize, maximize, restore, monitor (the next one) or a REGIONS name (on the window's own monitor).
    True only if the window really ended up that way (apps with a minimum size, or running as admin, may refuse)."""
    if not _user32:
        return False
    old = None
    try:
        old = _user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))
    except Exception:
        pass
    try:
        if verb == "restore" and restore_recent and _minimized and _user32.IsWindow(_minimized[-1]) and _user32.IsIconic(_minimized[-1]):
            hwnd = _minimized.pop()
        if not hwnd or not _user32.IsWindow(hwnd):
            return False
        if verb == "minimize":
            _user32.ShowWindow(hwnd, 6)
            time.sleep(0.2)
            if _user32.IsIconic(hwnd):
                _minimized[:] = (_minimized + [hwnd])[-10:]
                return True
            return False
        if verb == "maximize":
            _user32.ShowWindow(hwnd, 3)
            time.sleep(0.2)
            return bool(_user32.IsZoomed(hwnd))
        if verb == "restore":
            _user32.ShowWindow(hwnd, SW_RESTORE)
            time.sleep(0.2)
            return not _user32.IsIconic(hwnd)
        was_max = bool(_user32.IsZoomed(hwnd))
        if was_max or _user32.IsIconic(hwnd):
            _user32.ShowWindow(hwnd, SW_RESTORE)
            time.sleep(0.2)
        area = _area_of(hwnd)
        if verb == "monitor":
            screens = monitors()
            if len(screens) < 2 or area not in screens:
                return False
            dst = screens[(screens.index(area) + 1) % len(screens)]
            _set_visible_rect(hwnd, *carried_rect(_visible_rect(hwnd), area, dst))
            time.sleep(0.2)
            _set_visible_rect(hwnd, *carried_rect(_visible_rect(hwnd), _area_of(hwnd), dst))   # sizes change with DPI
            time.sleep(0.2)
            moved = _area_of(hwnd) == dst
            if moved and was_max:
                _user32.ShowWindow(hwnd, 3)
            return moved
        if verb not in REGIONS:
            return False
        want = region_rect(area, verb)
        _set_visible_rect(hwnd, *want)
        time.sleep(0.2)
        return all(abs(a - b) <= 24 for a, b in zip(_visible_rect(hwnd), want))
    finally:
        if old:
            _user32.SetThreadDpiAwarenessContext(old)
