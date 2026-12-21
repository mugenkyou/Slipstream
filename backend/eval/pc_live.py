"""Drive REAL Windows apps with the native controller: `python -m eval.pc_live` (moves the mouse for about a minute).

The planner is scripted, so this tests reading, clicking, typing, the risk rules and approvals, not a model. It touches
only Calculator, a new text file in a temp folder, and a local page in a throwaway browser profile. Every card is refused."""
from __future__ import annotations

import asyncio
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

WORK = Path(tempfile.mkdtemp(prefix="slipstream-pc-live-"))
os.environ["DATA_DIR"] = str(WORK / "data")

from app import approvals, db  # noqa: E402
from app.pc import pilot, windows  # noqa: E402

A = pilot.Action
results: list[tuple[str, bool, str]] = []


def find(snap, *names):
    for name in names:
        for i, e in enumerate(snap.elements):
            if e.name.lower() == name.lower():
                return i
    raise LookupError(f"no control named {names} in {snap.window!r}: {[e.name for e in snap.elements][:40]}")


async def wait_window(part: str, seconds: float = 12) -> int:
    from app.windows_layout import visible_windows
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        for hwnd, title in visible_windows():
            if part.lower() in title.lower():
                return hwnd
        await asyncio.sleep(0.3)
    raise LookupError(f"no window titled like {part!r}")


async def drive(name: str, hwnd: int, steps, check):
    """`steps` are functions of the current snapshot returning an Action."""
    queue = list(steps)

    async def observe():
        return await windows.on_worker(windows.read, hwnd)

    state = {}

    async def look():
        state["snap"] = await observe()
        return state["snap"]

    async def brain(system, user):
        return pilot.Moves(actions=[queue.pop(0)(state["snap"])] if queue else [A(action="done")])

    async def refuse():
        while True:
            for row in db.query("SELECT id FROM approvals WHERE status = 'pending'"):
                approvals.decide(row["id"], False, note="live test refuses every card")
            await asyncio.sleep(0.2)

    refuser = asyncio.create_task(refuse())
    t0 = time.perf_counter()
    try:
        out = await pilot.run(name, "task_live", observe=look, brain=brain)
        ok, note = check(out, await observe())
        if not ok:
            note += f" actions={out['actions']} evidence={out.get('records', [])}"
    except Exception as e:  # noqa: BLE001
        ok, note = False, f"{type(e).__name__}: {e}"
    finally:
        refuser.cancel()
    results.append((name, ok, f"{note} ({time.perf_counter() - t0:.1f} s)"))


def idle_seconds() -> float:
    import ctypes

    class LastInput(ctypes.Structure):
        _fields_ = [("size", ctypes.c_uint), ("tick", ctypes.c_uint)]

    info = LastInput(8, 0)
    ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info))
    return (ctypes.windll.kernel32.GetTickCount() - info.tick) / 1000


def running(name: str) -> bool:
    out = subprocess.run(["tasklist", "/FI", f"IMAGENAME eq {name}", "/NH"], capture_output=True, text=True).stdout
    return name.lower() in out.lower()


async def editor_checks() -> None:
    """Typing, a real Save dialog (saved and cancelled), Stop while typing, and the mouse being taken."""
    import ctypes
    from app import win_input
    from app.pc import control

    def external_escape():
        # Deliberately untagged. win_input._send stamps OURS, which the escape hook must ignore.
        for _ in range(2):
            if win_input.user32.GetForegroundWindow() != app:
                raise RuntimeError("test editor lost focus")
            ctypes.windll.user32.keybd_event(0x1B, 0, 0, 0)
            ctypes.windll.user32.keybd_event(0x1B, 0, 2, 0)
            time.sleep(0.12)

    script = Path(__file__).with_name("test_editor.ps1")
    proc = subprocess.Popen(["powershell", "-NoProfile", "-STA", "-ExecutionPolicy", "Bypass", "-File", str(script), str(WORK)],
                            creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        app = await wait_window("slipstream test editor", 20)
        await asyncio.sleep(1)
        saved = WORK / "from-dialog.txt"

        def body(s):
            return A(action="type", n=next(i for i, e in enumerate(s.elements) if e.type in ("edit", "document")), text="hello from pilot")

        def press(name):
            return lambda s: A(action="click", n=find(s, name))

        await drive("Editor: type, Save dialog, save", app, [body, press("Save as"), press("Save")],
                    lambda out, s: (saved.exists() and saved.read_text(encoding="utf-8-sig") == "hello from pilot",
                                    f"{out['status']}, file {'holds ' + repr(saved.read_text(encoding='utf-8-sig')) if saved.exists() else 'missing'}"))
        saved.unlink(missing_ok=True)
        await drive("Editor: Save dialog, cancel", app, [press("Save as"), press("Cancel")],
                    lambda out, s: (out["status"] == "done" and not saved.exists(), f"{out['status']}, file written: {saved.exists()}"))

        snap = await windows.on_worker(windows.read, app)
        box = next(e for e in snap.elements if e.type in ("edit", "document"))
        await windows.on_worker(windows.click, app, box.x, box.y)
        for name, interrupt in (("Stop while typing", lambda: control.stop("live test")),
                                ("Esc twice while typing", external_escape)):
            with control.drive():
                if win_input.user32.GetForegroundWindow() != app:
                    raise RuntimeError("test editor lost focus")
                win_input.key("ctrl", "a")
                win_input.key("delete")
            stopped = []

            def long_typing():
                try:
                    with control.drive():
                        win_input.type_text("x" * 4000, app)
                except control.Stopped:
                    stopped.append(time.perf_counter())

            job = asyncio.create_task(asyncio.to_thread(long_typing))
            await asyncio.sleep(0.4)
            t0 = time.perf_counter()
            await asyncio.to_thread(interrupt)
            await job
            ms = (stopped[0] - t0) * 1000 if stopped else -1
            results.append((name, bool(stopped), f"cut off after {ms:.0f} ms" if stopped else "typing ran to the end"))
            await asyncio.sleep(1.5)

        import threading
        threading.Timer(0.2, lambda: ctypes.windll.user32.mouse_event(1, 150, 100, 0, 0)).start()     # as if the user grabbed it
        try:
            await windows.on_worker(windows.click, app, box.x, box.y)
            results.append(("Mouse taken mid-click", False, "it clicked anyway"))
        except control.Stopped:
            results.append(("Mouse taken mid-click", True, "stopped without clicking"))
    finally:
        proc.terminate()


async def main() -> int:
    if idle_seconds() < 120 and "--now" not in sys.argv:
        print("SKIP: someone is using this PC (idle under 2 minutes). Run again when it is free, or pass --now.")
        return 2
    from app.windows_layout import browser_exe

    await editor_checks()
    if "--editor-only" in sys.argv:
        shutil.rmtree(WORK, ignore_errors=True)
        for name, ok, text in results:
            print(("PASS" if ok else "FAIL"), name, "-", text)
        return 0 if all(ok for _, ok, _ in results) else 1
    calc_was_open = running("CalculatorApp.exe")
    subprocess.Popen(["explorer.exe", "shell:AppsFolder\\Microsoft.WindowsCalculator_8wekyb3d8bbwe!App"])
    calc = await wait_window("Calculator")
    await asyncio.sleep(1)

    def button(*names):
        return lambda s: A(action="click", n=find(s, *names))

    await drive("Calculator: 30 + 44", calc,
                [button("Clear", "Clear entry"), button("Three"), button("Zero"), button("Plus"), button("Four"), button("Four"),
                 button("Equals")],
                lambda out, s: (out["status"] == "done" and any("74" in e.name for e in s.elements),
                                f"{out['status']}: " + next((e.name for e in s.elements if "Display is" in e.name), "no display read")))

    notepad_was_open = running("Notepad.exe")
    note = WORK / "pilot-note.txt"
    note.write_text("", encoding="utf-8")
    pad, others = 0, ["Notepad was already open"] if notepad_was_open else []
    if not notepad_was_open:
        subprocess.Popen(["notepad.exe", str(note)])
        pad = await wait_window("pilot-note")      # never types unless OUR file is the tab in front
        await asyncio.sleep(1)
        others = [e.name for e in (await windows.on_worker(windows.read, pad)).elements
                  if e.type == "tabitem" and "pilot-note" not in e.name]

    def editor(s):
        assert "pilot-note" in s.window, f"refusing to type: the window shows {s.window!r}"
        return next(i for i, e in enumerate(s.elements) if e.type in ("document", "edit"))

    if others:                                     # the user's own work is in this window: leave it completely alone
        results.append(("Notepad: type and save", False, "SKIPPED, Notepad already in use"))
    else:
        await drive("Notepad: type and save", pad,
                    [lambda s: A(action="type", n=editor(s), text="milk and eggs"), lambda s: A(action="key", text="ctrl+s")],
                    lambda out, s: (note.read_text(encoding="utf-8-sig") == "milk and eggs",
                                    f"{out['status']}: file holds {note.read_text(encoding='utf-8-sig')!r}"))

    page = WORK / "send.html"
    page.write_text("<!doctype html><title>pilot send test</title><h1>Chat</h1><input aria-label='Type a message' value='hi'>"
                    "<button onclick=\"document.title='pilot SENT'\">Send</button>", encoding="utf-8")
    exe = browser_exe("edge") or browser_exe("chrome")
    proc = subprocess.Popen([exe, f"--user-data-dir={WORK / 'profile'}", "--no-first-run", "--force-renderer-accessibility", "--disable-extensions",
                             f"--app={page.as_uri()}"])
    web = await wait_window("pilot send test", 20)
    await asyncio.sleep(3)
    snap = await windows.on_worker(windows.read, web)              # a new Edge profile may open a "Got it" prompt
    for e in snap.elements:
        if e.type == "button" and e.name == "Got it":
            await windows.on_worker(windows.click, snap.hwnd, e.x, e.y)
            await asyncio.sleep(1)
    await drive("Browser: Send is refused", web, [lambda s: A(action="click", n=find(s, "Send"))],
                lambda out, s: (out["status"] == "declined" and "SENT" not in s.window, f"{out['status']}, title {s.window!r}"))

    import ctypes
    for hwnd in ((web,) if calc_was_open else (calc, web)):
        ctypes.windll.user32.PostMessageW(hwnd, 0x0010, 0, 0)            # WM_CLOSE, only the windows opened here
    await asyncio.sleep(1)
    subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True)     # our throwaway browser
    from app import win_input
    from app.pc import control
    saved = note.read_text(encoding="utf-8-sig") == "milk and eggs"
    if not others and saved and "pilot-note" in win_input.title(pad) and win_input.focus(pad):
        with control.drive():
            win_input.key("ctrl", "w")                                   # close our saved tab, leave the user's tabs
    await asyncio.sleep(1.5)
    proc.terminate()
    shutil.rmtree(WORK, ignore_errors=True)
    for name, ok, text in results:
        print(("PASS" if ok else "FAIL"), name, "-", text)
    return 0 if all(ok for _, ok, _ in results) else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
