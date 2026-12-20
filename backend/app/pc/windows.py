"""Native Windows controller: read the front window through UI Automation, then click, type and press.

All UI Automation calls run on one dedicated thread (it is COM-bound). Nothing here decides whether an action is
allowed: `pc/pilot.py` asks `risk.py` first. Every input goes through `pc/control.py`."""
from __future__ import annotations

import asyncio
import contextvars
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

from .. import risk, win_input
from . import control

# name, type, rectangle, offscreen, is-password, has-focus, enabled, then (supported?, value) for Value, Toggle, Selection
_PROPS = (30005, 30003, 30001, 30022, 30019, 30008, 30010, 30043, 30045, 30041, 30086, 30036, 30079)
_VALUED = {"EditControl", "DocumentControl", "ComboBoxControl"}
_KEEP = {"ButtonControl", "CheckBoxControl", "ComboBoxControl", "DocumentControl", "EditControl", "HyperlinkControl",
         "ListItemControl", "MenuItemControl", "RadioButtonControl", "SplitButtonControl", "TabItemControl",
         "TreeItemControl", "DataItemControl", "SliderControl", "SpinnerControl", "TextControl"}
MAX_ELEMENTS = 150
MAX_WALK = 500
_worker: ThreadPoolExecutor | None = None
_com = []


@dataclass
class Snapshot:
    hwnd: int
    window: str
    elements: list[risk.Element]
    hidden: int = 0                  # controls read but left out, so the planner never assumes it saw everything


def available() -> bool:
    if sys.platform != "win32":
        return False
    try:
        import uiautomation  # noqa: F401
    except ImportError:
        return False
    return True


def _init_thread() -> None:
    import uiautomation as auto
    holder = auto.UIAutomationInitializerInThread()
    holder.__enter__()
    _com.append(holder)                                   # lives as long as the worker thread


async def on_worker(fn, *args):
    global _worker
    if _worker is None:
        _worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="uia", initializer=_init_thread)
    ctx = contextvars.copy_context()                      # so Stop's epoch check follows onto the worker
    return await asyncio.get_running_loop().run_in_executor(_worker, lambda: ctx.run(fn, *args))


def front_window() -> tuple[int, str]:
    from ..instant import target_window
    return target_window()


def active_dialog(hwnd: int) -> int:
    """A Save, Open or message box in front of `hwnd` is what has to be read and clicked, not the window behind it."""
    import ctypes
    user32 = ctypes.windll.user32
    if user32.IsWindowEnabled(hwnd):                  # only a modal dialog locks its owner; tips and bubbles do not
        return hwnd
    popup = user32.GetWindow(hwnd, 6)                 # GW_ENABLEDPOPUP
    return popup if popup and popup != hwnd and user32.IsWindowVisible(popup) else hwnd


def read(hwnd: int = 0) -> Snapshot:
    """The named controls of the front-most app window that is not Slipstream's own."""
    from uiautomation import uiautomation as U

    if not hwnd:
        hwnd, _ = front_window()
    if not hwnd:
        return Snapshot(0, "", [])
    app, hwnd = hwnd, active_dialog(hwnd)
    title = win_input.title(hwnd) or win_input.title(app)         # an untitled dialog keeps its app's name
    win = U.ControlFromHandle(hwnd)
    iu = U._AutomationClient.instance().IUIAutomation
    req = iu.CreateCacheRequest()
    for prop in _PROPS:
        req.AddProperty(prop)
    req.TreeScope = 7                                     # the element and everything under it
    req.TreeFilter = iu.CreateAndCondition(iu.RawViewCondition, iu.CreatePropertyCondition(30022, False))
    box = win.BoundingRectangle
    found: list[risk.Element] = []
    try:                                                  # a window closing mid-read raises: keep what was read
        stack = [win.Element.BuildUpdatedCache(req)]
        while stack and len(found) < MAX_WALK:
            e = stack.pop()
            kind = U.ControlTypeNames.get(e.CachedControlType, "")
            r = e.CachedBoundingRectangle
            x, y = (r.left + r.right) // 2, (r.top + r.bottom) // 2
            name = (e.CachedName or "").strip()[:120]
            visible = r.right > r.left and r.bottom > r.top and box.left <= x <= box.right and box.top <= y <= box.bottom
            if visible and kind in _KEEP and (name or kind in ("EditControl", "DocumentControl", "ButtonControl")):
                password = bool(e.GetCachedPropertyValue(30019))
                prop = e.GetCachedPropertyValue
                value = str(prop(30045) or "")[:200] if kind in _VALUED and not password and prop(30043) else None
                checked = bool(prop(30086) == 1) if prop(30041) else bool(prop(30079)) if prop(30036) else None
                found.append(risk.Element(x, y, kind.removesuffix("Control").lower(), name, title, password,
                                          bool(prop(30008)), value, bool(prop(30010)), checked))
            kids = e.GetCachedChildren()
            if kids:
                stack += [kids.GetElement(i) for i in range(kids.Length - 1, -1, -1)]
    except Exception:  # noqa: BLE001 - a partial reading is still a reading
        pass
    kept = trim(found, MAX_ELEMENTS)
    return Snapshot(hwnd, title, kept, len(found) - len(kept))


def trim(found: list, limit: int) -> list:
    """At most `limit`, in screen order. Plain text goes first: a control is worth more than a paragraph."""
    extra = len(found) - limit
    if extra <= 0:
        return found
    drop = set([i for i in range(len(found) - 1, -1, -1) if found[i].type == "text"][:extra])
    return [e for i, e in enumerate(found) if i not in drop][:limit]


def _on_top(hwnd: int, x: int, y: int) -> bool:
    """Would a click here land in this window (or a dialog it owns)?"""
    import ctypes
    from ctypes import wintypes

    from ..screen_click import _Physical
    user32 = ctypes.WinDLL("user32")
    user32.WindowFromPoint.argtypes, user32.WindowFromPoint.restype = [wintypes.POINT], wintypes.HWND
    user32.GetAncestor.restype = wintypes.HWND
    with _Physical():
        hit = user32.WindowFromPoint(wintypes.POINT(x, y))
    return bool(hit) and user32.GetAncestor(hit, 3) == user32.GetAncestor(wintypes.HWND(hwnd), 3)


def click(hwnd: int, x: int, y: int) -> None:
    from ..screen_click import _glide_click
    with control.drive():
        if not win_input.focus(hwnd):
            raise RuntimeError("Windows did not bring that window to the front")
        if not _on_top(hwnd, x, y):
            raise RuntimeError("another window is covering that spot")
        _glide_click(x, y)


def type_text(hwnd: int, text: str) -> None:
    with control.drive():
        if not win_input.focus(hwnd):
            raise RuntimeError("Windows did not bring that window to the front")
        win_input.type_text(text, hwnd)


def press(hwnd: int, combo: str) -> None:
    keys = risk.normalize_combo(combo).split("+")
    missing = [k for k in keys if k not in win_input.VK]
    if missing:
        raise ValueError(f"unknown key: {', '.join(missing)}")
    with control.drive():
        if not win_input.focus(hwnd):
            raise RuntimeError("Windows did not bring that window to the front")
        win_input.key(*keys)


def scroll(hwnd: int, notches: int) -> None:
    from ..instant import _wheel
    with control.drive():
        win_input.focus(hwnd)
        _wheel(hwnd, max(-20, min(20, notches)))


def open_app(name: str) -> str:
    from .. import app_launch
    app_launch.warm()
    out = app_launch.open_app(name)
    return out.get("error") or f"opened {out.get('app', name)}"
