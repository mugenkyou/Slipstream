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
            note += f"\n      summary={out['summary']!r}\n      steps={out['history']}\n      controls={[e.name for e in state['snap'].elements][:30]}"
    except Exception as e:  # noqa: BLE001
        ok, note = False, f"{type(e).__name__}: {e}"
    finally:
        refuser.cancel()
    results.append((name, ok, f"{note} ({time.perf_counter() - t0:.1f} s)"))


async def main() -> int:
    from app.windows_layout import browser_exe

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

    note = WORK / "pilot-note.txt"
    note.write_text("", encoding="utf-8")
    subprocess.Popen(["notepad.exe", str(note)])
    pad = await wait_window("pilot-note")          # never types unless OUR file is the tab in front
    others = [e.name for e in (await windows.on_worker(windows.read, pad)).elements
              if e.type == "tabitem" and "pilot-note" not in e.name]

    def editor(s):
        assert "pilot-note" in s.window, f"refusing to type: the window shows {s.window!r}"
        return next(i for i, e in enumerate(s.elements) if e.type in ("document", "edit"))

    if others:                                     # the user's own work is in this window: leave it completely alone
        results.append(("Notepad: type and save", False, f"SKIPPED, your tabs are open there: {others}"))
    else:
        await drive("Notepad: type and save", pad,
                    [lambda s: A(action="type", n=editor(s), text="milk and eggs"), lambda s: A(action="key", text="ctrl+s")],
                    lambda out, s: (note.read_text(encoding="utf-8-sig") == "milk and eggs",
                                    f"{out['status']}: file holds {note.read_text(encoding='utf-8-sig')!r}"))

    page = WORK / "send.html"
    page.write_text("<!doctype html><title>pilot send test</title><h1>Chat</h1><input aria-label='Type a message' value='hi'>"
                    "<button onclick=\"document.title='pilot SENT'\">Send</button>", encoding="utf-8")
    exe = browser_exe("edge") or browser_exe("chrome")
    proc = subprocess.Popen([exe, f"--user-data-dir={WORK / 'profile'}", "--no-first-run", "--force-renderer-accessibility",
                             f"--app={page.as_uri()}"])
    web = await wait_window("pilot send test", 20)
    await asyncio.sleep(2)
    await drive("Browser: Send is refused", web, [lambda s: A(action="click", n=find(s, "Send"))],
                lambda out, s: (out["status"] == "declined" and "SENT" not in s.window, f"{out['status']}, title {s.window!r}"))

    import ctypes
    for hwnd in (calc, web):
        ctypes.windll.user32.PostMessageW(hwnd, 0x0010, 0, 0)            # WM_CLOSE, only the windows opened here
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
