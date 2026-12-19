"""Slipstream app launcher (what the Slipstream desktop / Start menu shortcut runs). No console windows.

1. If the backend is not answering on http://127.0.0.1:<PORT>/health, start it hidden (backend/.venv, logs in backend/data/).
2. Wait for it, then show Slipstream bar (the backend starts it in the top-right corner).
Opening the app again while Slipstream runs just brings the bar back.
"""
import json
import os
import pathlib
import subprocess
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


def main() -> None:
    proc = None
    if not healthy():
        proc = start_backend()
        for _ in range(120):                  # first start loads models: allow up to 2 minutes
            if healthy():
                break
            time.sleep(1)
    show_bar()
    if proc:                                  # only the launcher that started it watches it
        watch(proc)


if __name__ == "__main__":
    main()
