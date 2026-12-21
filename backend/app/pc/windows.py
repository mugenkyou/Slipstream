"""Native Windows controller: read the front window through UI Automation, then click, type and press.

All UI Automation calls run on one dedicated thread (it is COM-bound). Nothing here decides whether an action is
allowed: `pc/pilot.py` asks `risk.py` first. Every input goes through `pc/control.py`."""
from __future__ import annotations

import asyncio
import contextvars
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

from .. import risk, win_input
from . import control

# name, type, rectangle, offscreen, is-password, has-focus, enabled, then (supported?, value) for Value, Toggle, Selection
_PROPS = (30011, 30005, 30003, 30001, 30022, 30019, 30008, 30010, 30043, 30045, 30041, 30086, 30036, 30079)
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
    partial: bool = False
    observed_at: float = field(default_factory=time.monotonic)
    inventory: list[risk.Element] = field(default_factory=list, repr=False)
    owner: int = 0
    process_id: int = 0
    monitor: int = 0
    dpi: int = 0


class NotSent(RuntimeError):
    """Refused before any input reached the app, so looking again and replanning is safe."""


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


def read(hwnd: int = 0, query: str = "") -> Snapshot:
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
    partial = False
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
                value = str(prop(30045) or "")[:20000] if kind in _VALUED and not password and prop(30043) else None
                checked = bool(prop(30086) == 1) if prop(30041) else bool(prop(30079)) if prop(30036) else None
                item = risk.Element(x, y, kind.removesuffix("Control").lower(), name, title, password,
                                    bool(prop(30008)), value, bool(prop(30010)), checked, str(prop(30011) or ""),
                                    (r.left, r.top, r.right, r.bottom))
                if item not in found:       # Explorer lists a context menu twice; the same thing twice is not a choice
                    found.append(item)
            kids = e.GetCachedChildren()
            if kids:
                stack += [kids.GetElement(i) for i in range(kids.Length - 1, -1, -1)]
    except Exception:  # noqa: BLE001 - a partial reading is still a reading
        partial = True
    else:
        partial = bool(stack)
    kept = trim(found, MAX_ELEMENTS, query)
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.WinDLL("user32")
    user32.MonitorFromWindow.restype = wintypes.HANDLE
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(pid))
    monitor = user32.MonitorFromWindow(wintypes.HWND(hwnd), 2)
    return Snapshot(hwnd, title, kept, len(found) - len(kept), partial, inventory=found, owner=app if app != hwnd else 0,
                    process_id=pid.value, monitor=monitor, dpi=user32.GetDpiForWindow(wintypes.HWND(hwnd)))


def trim(found: list, limit: int, query: str = "") -> list:
    """At most `limit`, in screen order. Plain text goes first: a control is worth more than a paragraph."""
    extra = len(found) - limit
    if extra <= 0:
        return found
    words = {w for w in query.casefold().split() if len(w) > 2}

    terms = [words.intersection(e.name.casefold().split()) for e in found]
    counts = Counter(w for row in terms for w in row)

    def priority(i):
        e = found[i]
        return (e.focused, sum(1 / counts[w] for w in terms[i]), e.type != "text")

    keep = sorted(range(len(found)), key=priority, reverse=True)[:limit]
    return [found[i] for i in sorted(keep)]


def _owned_choice(user32, hwnd, root, target):
    """Dropdowns and menus draw their items in their own popup above the parent. The caller still has to find exactly
    this item at the point; a dialog of the app locks its owner, so it never passes."""
    if not root or not target or target.type not in ("listitem", "menuitem") or not target.name:
        return False
    import ctypes
    pid, owner_pid = ctypes.c_ulong(), ctypes.c_ulong()
    user32.GetWindowThreadProcessId(root, ctypes.byref(pid))
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner_pid))
    if not pid.value or pid.value != owner_pid.value:
        return False
    if target.type == "listitem":
        return user32.GetWindow(root, 4) == hwnd
    return bool(user32.IsWindowEnabled(hwnd))


def _on_top(hwnd: int, x: int, y: int, target=None) -> bool:
    """Would a click here land in this exact top-level window?"""
    import ctypes
    from ctypes import wintypes

    from ..screen_click import _Physical
    user32 = ctypes.WinDLL("user32")
    user32.WindowFromPoint.argtypes, user32.WindowFromPoint.restype = [wintypes.POINT], wintypes.HWND
    user32.GetAncestor.restype = wintypes.HWND
    with _Physical():
        hit = user32.WindowFromPoint(wintypes.POINT(x, y))
    root = user32.GetAncestor(wintypes.HWND(hit), 2) if hit else None
    return bool(root and (root == hwnd or _owned_choice(user32, hwnd, root, target)))


def _under_xaml_overlay(hwnd, x, y, target) -> bool:
    """A WinUI banner or prompt is drawn over the app's text area, yet hit testing still answers with that text area.
    The button can then only be pressed by name, never by point."""
    if target is None or target.type != "button" or not _on_top(hwnd, x, y):
        return False
    import uiautomation as auto
    node = auto.ControlFromPoint(x, y)
    return bool(node and node.ControlTypeName == "DocumentControl")


def _matches(node, target):
    if not node or not node.IsEnabled or node.IsOffscreen or node.IsPassword:
        return False
    r = node.BoundingRectangle
    return (node.ControlTypeName.removesuffix("Control").lower() == target.type
            and (node.Name or "").strip()[:120] == target.name
            and (node.AutomationId or "") == target.automation_id
            and r.left <= target.x < r.right and r.top <= target.y < r.bottom)


def require_focus(hwnd, target, wait: float = 0.0):
    """`wait` covers the moment between a click and the app moving focus. Not `NotSent`: a click, and between batches
    some of the text, may already have reached the app."""
    import uiautomation as auto
    end = time.monotonic() + wait
    while win_input.user32.GetForegroundWindow() != hwnd or not _matches(auto.GetFocusedControl(), target):
        control.check()
        if time.monotonic() >= end:
            raise RuntimeError("The intended field does not have focus")
        time.sleep(0.05)


def _live(hwnd, target) -> list:
    """The controls in `hwnd` that are exactly `target` right now, found by name, not by screen point."""
    import uiautomation as auto
    from uiautomation import uiautomation as provider
    iu = provider._AutomationClient.instance().IUIAutomation
    hits = auto.ControlFromHandle(hwnd).Element.FindAll(4, iu.CreatePropertyCondition(30005, target.name))
    if hits.Length > 16:
        return []
    choices = [auto.Control.CreateControlFromElement(hits.GetElement(i)) for i in range(hits.Length)]
    return [c for c in choices if _matches(c, target)]


def _under_own_popup(hwnd: int, x: int, y: int) -> bool:
    """Is the point covered by a suggestion list or tooltip of this same window? Those never take focus;
    a dialog does, and locks its owner."""
    import ctypes
    from ctypes import wintypes

    from ..screen_click import _Physical
    user32 = ctypes.WinDLL("user32")
    user32.WindowFromPoint.argtypes, user32.WindowFromPoint.restype = [wintypes.POINT], wintypes.HWND
    user32.GetAncestor.restype = user32.GetWindow.restype = wintypes.HWND
    with _Physical():
        hit = user32.WindowFromPoint(wintypes.POINT(x, y))
    root = user32.GetAncestor(wintypes.HWND(hit), 2) if hit else None
    return bool(root and root != hwnd and user32.GetWindow(wintypes.HWND(root), 4) == hwnd
                and user32.GetWindowLongW(wintypes.HWND(root), -20) & 0x08000000       # WS_EX_NOACTIVATE
                and user32.IsWindowEnabled(wintypes.HWND(hwnd)))


def focus_field(hwnd: int, target) -> None:
    """Focus a field without clicking, for when the app's own popup lies over it."""
    with control.drive():
        if not win_input.focus(hwnd) or not _under_own_popup(hwnd, target.x, target.y):
            raise NotSent("another window is covering that spot")
        found = _live(hwnd, target)
        if len(found) != 1:
            raise NotSent("The covered field could not be identified")
        control.check()
        found[0].SetFocus()


def click(hwnd: int, x: int, y: int, target=None, right: bool = False, times: int = 1) -> str:
    """Every RuntimeError from here is raised before the button goes down."""
    try:
        return _click(hwnd, x, y, target, right, times)
    except RuntimeError as exc:
        raise NotSent(str(exc)) from exc


def _click(hwnd: int, x: int, y: int, target, right: bool, times: int) -> str:
    from ..screen_click import _glide_click
    with control.drive():
        if not win_input.focus(hwnd):
            raise RuntimeError("Windows did not bring that window to the front")

        def validate():
            if not _on_top(hwnd, x, y, target):
                raise RuntimeError("another window is covering that spot")
            if target is None:
                return None
            import uiautomation as auto
            node = auto.ControlFromPoint(x, y)
            if (target.type == "listitem" and node and node.ControlTypeName == "DocumentControl"
                    and node.FrameworkId == "Chrome" and not _on_top(hwnd, x, y)):
                # Chromium exposes popup items under the document but returns the
                # document for point hits. Resolve one exact live item at that point.
                matched = _live(hwnd, target)
                if len(matched) == 1 and _on_top(hwnd, x, y, target):
                    return matched[0]
            inside = ["TextControl", "ImageControl", "PaneControl"]
            if target.type in ("listitem", "dataitem"):
                inside.append("EditControl")            # Explorer exposes each column of a file row as an edit
            for _ in range(4):  # a nested label may receive the hit
                if _matches(node, target):
                    return node
                if not node or node.ControlTypeName not in inside:
                    break
                node = node.GetParentControl()
            raise RuntimeError("The control at the click point changed")

        if not right and times == 1 and _under_xaml_overlay(hwnd, x, y, target):
            found = _live(hwnd, target)
            pattern = found[0].GetInvokePattern() if len(found) == 1 and found[0].FrameworkId == "XAML" else None
            if pattern is not None:
                control.check()
                pattern.Invoke(waitTime=0)
                return "invoke"
        node = validate()
        # WinForms Invoke can synchronously wait for a modal dialog to close, wedging
        # the only UIA worker that could read it. Use the pointer for native controls.
        # WinUI pop-up menus (Notepad's File menu) ignore a pointer that was placed rather than moved
        if (not right and times == 1 and node is not None
                and (target.type, node.FrameworkId) in (("button", "Chrome"), ("menuitem", "XAML"))):
            pattern = node.GetInvokePattern()
            if pattern is not None:
                control.check()
                pattern.Invoke(waitTime=0)
                return "invoke"
        _glide_click(x, y, validate=validate, right=right, times=times)
        return "pointer"


def type_text(hwnd: int, text: str, target=None) -> None:
    with control.drive():
        guard = (lambda: require_focus(hwnd, target)) if target else None
        win_input.type_text(text, hwnd, guard)


def press(hwnd: int, combo: str) -> None:
    keys = risk.normalize_combo(combo).split("+")
    missing = [k for k in keys if k not in win_input.VK]
    if missing:
        raise ValueError(f"unknown key: {', '.join(missing)}")
    with control.drive():
        if win_input.user32.GetForegroundWindow() != hwnd:
            raise RuntimeError("The window lost focus")
        win_input.key(*keys)


def scroll(hwnd: int, notches: int) -> None:
    from ..instant import _wheel
    with control.drive():
        if not win_input.focus(hwnd):
            raise RuntimeError("Cannot scroll without focus")
        _wheel(hwnd, max(-20, min(20, notches)))


def open_app(name: str) -> str:
    from .. import app_launch
    app_launch.warm()
    out = app_launch.open_app(name)
    return out.get("error") or f"opened {out.get('app', name)}"
