"""Slipstream app launcher (what the Slipstream desktop / Start menu shortcut runs). No console windows.

1. If the backend is not answering on http://127.0.0.1:<PORT>/health, start it hidden (backend/.venv, logs in backend/data/).
2. Wait for it, then show Slipstream bar (the backend starts it in the top-right corner).
Opening the app again while Slipstream runs just brings the bar back.
"""
import base64
import json
import os
import pathlib
import subprocess
import sys
import time
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend"
PORT = os.getenv("PORT", "8080")
BASE = f"http://127.0.0.1:{PORT}"
HIDDEN = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def healthy() -> bool:
    try:
        with urllib.request.urlopen(f"{BASE}/health", timeout=2) as r:
            return r.status == 200
    except Exception:
        return False


def start_backend() -> subprocess.Popen:
    logs = BACKEND / "data"
    logs.mkdir(parents=True, exist_ok=True)
    python = BACKEND / ".venv" / "Scripts" / "python.exe"     # not pythonw: the firewall lets python.exe take the phone's connections
    return subprocess.Popen([str(python), "-m", "app.main"], cwd=BACKEND, creationflags=HIDDEN,
                     stdin=subprocess.DEVNULL, stdout=open(logs / "slipstream_app.out.log", "ab"),
                     stderr=open(logs / "slipstream_app.err.log", "ab"))


def watch(proc: subprocess.Popen) -> None:
    """Restart a crashed backend a few times with growing pauses, then give up. A clean exit is left alone.
    Restarting repeats nothing irreversible: the backend never re-runs a task that had side effects."""
    delays = [2, 10, 60]
    while True:
        started = time.monotonic()
        if proc.wait() == 0:
            return
        if time.monotonic() - started > 600:        # it ran fine for a while: this is a new problem
            delays = [2, 10, 60]
        if not delays:
            return
        time.sleep(delays.pop(0))
        if healthy():                                # someone else started it
            return
        proc = start_backend()


def show_bar() -> None:
    req = urllib.request.Request(f"{BASE}/api/v1/slipstream", data=json.dumps({"visible": True}).encode(), method="PUT",
                                 headers={"content-type": "application/json"})
    try:
        urllib.request.urlopen(req, timeout=10).read()
    except Exception:
        pass                                  # the backend also opens the bar by itself at startup


def wait_for_backend() -> bool:
    for _ in range(240):                      # first start loads models: allow up to 2 minutes
        if healthy():
            return True
        time.sleep(0.5)
    return False


def splash_html(state: str, still: bool) -> str:
    """One avatar on midnight: the animated SVG, or the static PNG when Windows animation effects are off."""
    folder = BACKEND / "app" / "static" / "brand"
    file = folder / (f"avatar-{state}-256.png" if still else f"avatar-{state}.svg")
    mime = "image/png" if still else "image/svg+xml"
    data = base64.b64encode(file.read_bytes()).decode()
    fade = "" if still else "transition:opacity .25s"
    return (f'<body style="margin:0;height:100vh;display:grid;place-items:center;background:#0A0E24;{fade}">'
            f'<img width="220" height="220" alt="Slipstream" src="data:{mime};base64,{data}"></body>')


def splash() -> None:
    """While the backend starts: working, then done once it answers, then a short fade."""
    try:
        import webview
        sys.path.insert(0, str(ROOT / "desktop"))
        from brand import animations_on
        still = not animations_on()
        win = webview.create_window("Slipstream is starting", html=splash_html("working", still), width=360, height=360,
                                    frameless=True, on_top=True, background_color="#0A0E24")

        def run() -> None:
            began = time.monotonic()
            up = wait_for_backend()
            time.sleep(max(0.0, 2 - (time.monotonic() - began)))
            win.load_html(splash_html("done" if up else "error", still))
            time.sleep(0.7 if up else 3)
            if not still:
                win.evaluate_js("document.body.style.opacity = 0")
                time.sleep(0.25)
            win.destroy()

        webview.start(run, gui="edgechromium", icon=str(ROOT / "desktop" / "assets" / "slipstream.ico"))
    except Exception as exc:                  # no splash must never mean no app
        print("splash unavailable:", exc)
    wait_for_backend()


def main() -> None:
    proc = None
    if not healthy():
        proc = start_backend()
        splash()
    show_bar()
    if proc:                                  # only the launcher that started it watches it
        watch(proc)


if __name__ == "__main__":
    main()
