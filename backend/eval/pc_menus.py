"""Live Windows check without a model: menus, double-click, Stop, a covered window and window commands.
MOVES THE REAL MOUSE.  backend/.venv/Scripts/python backend/eval/pc_menus.py  (exit 1 if any check fails)"""
import asyncio
import ctypes
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
WORK = Path(tempfile.mkdtemp(prefix="slipstream-live-"))
os.environ.update(LLM_PROVIDERS="", DATA_DIR=str(WORK / "data"))

from app import risk, screen_click, windows_layout                            # noqa: E402
from app.pc import control, pilot, windows                      # noqa: E402

A, TITLE, results = pilot.Action, "slipstream live check", []
FRONT = False               # True: let the Pilot pick the front window, as a real request does


async def authorize(c, args, **kw):
    if c.decision is not risk.Decision.ALLOW:
        raise risk.Refused("this check refuses every card")
    return args


def check(name, ok, detail=""):
    results.append(ok)
    print(f"{'PASS' if ok else 'FAIL'} {name} {detail}", flush=True)


def log():
    f = WORK / "menu.log"
    return f.read_text(errors="replace").split() if f.exists() else []


_seen = [""]


def typed():
    try:
        _seen[0] = (WORK / "typed.txt").read_text(errors="replace")
        return _seen[0]
    except OSError:                                       # not there yet, or being written
        return _seen[0]


async def with_app(body):
    _seen[0] = ""
    for name in ("menu.log", "typed.txt"):
        (WORK / name).unlink(missing_ok=True)
    p = subprocess.Popen(["powershell", "-NoProfile", "-STA", "-ExecutionPolicy", "Bypass", "-File",
                          str(Path(__file__).with_name("test_menus.ps1")), str(WORK)], creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        end, hwnd = time.time() + 15, 0
        while not hwnd and time.time() < end:
            hwnd = next((h for h, t in windows_layout.visible_windows() if t == TITLE), 0)
            await asyncio.sleep(0.2)
        await asyncio.sleep(1)
        await body(hwnd)
    finally:
        p.kill()
        await asyncio.sleep(0.5)


async def drive(hwnd, goal, *steps):
    """The real Pilot; only the planner is a fixed list of (action, label, text)."""
    it, view = iter(steps), None

    async def observe():
        nonlocal view
        view = await windows.on_worker(windows.read, 0 if FRONT else hwnd)
        return view

    async def brain(system, user):
        step = next(it, None)
        if step is None:
            return pilot.Moves(actions=[A(action="done", text="ok")])
        kind, label, text = (*step, "")[:3]
        hits = [i for i, e in enumerate(view.elements) if e.name == label and e.type != "text"]
        if len(hits) != 1:
            return pilot.Moves(actions=[A(action="fail", text=f"{label}: found {len(hits)}")])
        return pilot.Moves(actions=[A(action=kind, n=hits[0], text=text)])

    return await pilot.run(goal, "task_live", observe=observe, brain=brain)


def menu_case(name, goal, expected, *steps):
    async def body(hwnd):
        out = await drive(hwnd, goal, *steps)
        await asyncio.sleep(0.5)
        check(name, log() == expected, f"app log {log()}, status {out['status']}")
    return with_app(body)


async def stop_typing(hwnd):
    text = "slipstream " * 400
    task = asyncio.create_task(drive(hwnd, "type a long note", ("type", "Long note", text)))
    end = time.time() + 20
    while len(typed()) < 40 and time.time() < end:
        await asyncio.sleep(0.02)
    at_stop = len(typed())
    control.stop("live check")
    out = await task
    await asyncio.sleep(1)
    settled = len(typed())
    await asyncio.sleep(1)
    # input already queued in Windows (batches of 16 characters) may still arrive; nothing new may be sent
    check("stop while typing", out["status"] == "stopped" and 0 < at_stop and settled - at_stop <= 64 and len(typed()) == settled < len(text),
          f"{at_stop}/{len(text)} at Stop, {settled - at_stop} queued arrived after, status {out['status']}")


async def stop_clicking(hwnd):
    task = asyncio.create_task(drive(hwnd, "open notes.txt", ("double_click", "notes.txt")))
    at = (ctypes.c_long * 2)()
    ctypes.windll.user32.GetCursorPos(ctypes.byref(at))
    start, end = tuple(at), time.time() + 20
    while tuple(at) == start and time.time() < end:            # the pointer has started to glide
        await asyncio.sleep(0.01)
        ctypes.windll.user32.GetCursorPos(ctypes.byref(at))
    control.stop("live check")
    out = await task
    await asyncio.sleep(0.8)
    check("stop before the click lands", out["status"] == "stopped" and log() == [], f"log {log()}, status {out['status']}")


async def covered(hwnd):
    ctypes.windll.user32.SetWindowPos(ctypes.c_void_p(hwnd), ctypes.c_void_p(-2), 0, 0, 0, 0, 0x13)   # no longer on top
    view = await windows.on_worker(windows.read, hwnd)
    button = next(e for e in view.elements if e.name == "Budget row" and e.type == "button")
    cover = subprocess.Popen(["powershell", "-NoProfile", "-STA", "-Command",
        "Add-Type -AssemblyName System.Windows.Forms; $f=New-Object Windows.Forms.Form; $f.Text='slipstream cover';"
        "$f.TopMost=$true; [void]$f.ShowDialog()"], creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        end, on_top = time.time() + 20, False
        while time.time() < end and not on_top:                 # judge nothing until the cover really is over the button
            await asyncio.sleep(0.3)
            front = next((h for h, t in windows_layout.visible_windows() if t == "slipstream cover"), 0)
            if front:       # put it over the button, on top: a new window may open on another screen or underneath
                with screen_click._Physical():
                    ctypes.windll.user32.SetWindowPos(ctypes.c_void_p(front), ctypes.c_void_p(-1),
                                                      button.x - 200, button.y - 150, 400, 300, 0x10)
            on_top = bool(front) and not windows._on_top(hwnd, button.x, button.y)
        if not on_top:
            return check("covered window is not clicked", False, "the cover never appeared, nothing was tested")
        try:
            with control.drive():
                await windows.on_worker(windows.click, hwnd, button.x, button.y, button)
            refused = ""
        except windows.NotSent as e:
            refused = str(e)
        await asyncio.sleep(0.5)
        check("covered window is not clicked", bool(refused) and log() == [], f"{refused!r}, log {log()}")
    finally:
        cover.kill()


async def explorer_menu():
    """A real Explorer window: file rows are made of cells, and its context menu is listed twice."""
    folder = WORK / "slipstream live folder"
    folder.mkdir()
    (folder / "alpha.txt").write_text("alpha")
    opened = lambda part: next((h for h, t in windows_layout.visible_windows() if part in t.lower()), 0)
    subprocess.Popen(["explorer.exe", str(folder)])
    end = time.time() + 15
    while not opened("slipstream live folder") and time.time() < end:
        await asyncio.sleep(0.3)
    hwnd = opened("slipstream live folder")
    await asyncio.sleep(2)
    view = await windows.on_worker(windows.read, hwnd)
    row = next((e.name for e in view.elements if e.type == "listitem" and e.name.startswith("alpha")), "alpha")
    await drive(hwnd, "right click alpha and choose Properties", ("right_click", row), ("click", "Properties"))
    await asyncio.sleep(1.5)
    dialog = opened("alpha properties") or opened("alpha.txt properties")
    check("Explorer context menu", bool(dialog))
    for h in (dialog, hwnd):
        if h:
            ctypes.windll.user32.PostMessageW(h, 0x10, 0, 0)          # WM_CLOSE: only the two windows opened here


async def window_commands(hwnd):
    u = ctypes.windll.user32
    for action, state in (("maximize", lambda: u.IsZoomed(hwnd)), ("restore", lambda: not u.IsZoomed(hwnd)),
                          ("minimize", lambda: u.IsIconic(hwnd)), ("restore", lambda: not u.IsIconic(hwnd))):
        with control.drive():
            said = windows_layout.window_action(hwnd, action)
        await asyncio.sleep(0.6)
        check(f"window {action}", bool(said) and bool(state()))


async def main():
    risk.authorize = authorize
    await menu_case("native menu", "click File then Export report", ["export"],
                    ("click", "File"), ("click", "Export report"))
    await menu_case("context menu", "right click Budget row and rename it", ["rename"],
                    ("right_click", "Budget row"), ("click", "Rename row"))
    await menu_case("double click", "double click notes.txt to open it", ["open", "notes.txt"],
                    ("double_click", "notes.txt"))
    global FRONT
    FRONT = True
    await menu_case("native menu, front window", "click File then Export report", ["export"],
                    ("click", "File"), ("click", "Export report"))
    await menu_case("context menu, front window", "right click Budget row and rename it", ["rename"],
                    ("right_click", "Budget row"), ("click", "Rename row"))
    FRONT = False
    for body in (stop_typing, stop_clicking, covered, window_commands):
        await with_app(body)
    await explorer_menu()
    print(f"{sum(results)}/{len(results)} passed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
