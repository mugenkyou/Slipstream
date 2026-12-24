"""Settings > Voice and audio: install, check, repair and remove a speech engine, one job at a time.

The work is done by desktop/voice/install.py in a process of its own, which only ever gets a known action and a known engine
name. Works only from this computer (desktop_app.guard): a phone cannot install programs here."""
from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import shutil
import signal
import subprocess
import sys
from collections import deque
from enum import Enum

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from . import db, speech_engines, ui_prefs, wake_ear
from .desktop_app import guard
from .events import bus

log = logging.getLogger("slipstream.engines")
SCRIPT = speech_engines.CODE / "install.py"
_SECRET = re.compile(r"KEY|TOKEN|SECRET|PASSWORD|CREDENTIAL", re.I)


class Action(str, Enum):
    install = "install"
    update = "update"
    repair = "repair"
    verify = "verify"
    uninstall = "uninstall"


class Job:
    """The one installation that is running, or the last one."""

    def __init__(self) -> None:
        self.engine = self.action = ""
        self.running = self.cancelled = False
        self.stage: dict = {}
        self.error = ""
        self.log: deque[str] = deque(maxlen=400)
        self._proc: asyncio.subprocess.Process | None = None
        self._task: asyncio.Task | None = None

    def view(self) -> dict:
        return {"engine": self.engine, "action": self.action, "running": self.running, "cancelled": self.cancelled,
                "error": self.error, **{k: self.stage.get(k) for k in ("stage", "text", "done", "total")}}

    async def start(self, action: Action, engine: str) -> None:
        if self.running:
            raise HTTPException(409, "Another engine is being installed. Wait for it, or cancel it.")
        self.engine, self.action, self.running, self.cancelled = engine, action.value, True, False
        self.stage, self.error = {"stage": "check", "text": "Starting"}, ""
        self.log.clear()
        _remember(engine if action is Action.install else "")
        if action is not Action.verify:
            wake_ear.ear.close()                           # Windows will not replace or delete files that are in use
        self._task = asyncio.create_task(self._run("install" if action is Action.update else action.value, engine))

    async def _run(self, action: str, engine: str) -> None:
        try:
            env = {**{k: v for k, v in os.environ.items() if not _SECRET.search(k)},
                   "SLIPSTREAM_VOICE_HOME": str(speech_engines.home()), "PYTHONIOENCODING": "utf-8"}
            self._proc = await asyncio.create_subprocess_exec(
                sys.executable, str(SCRIPT), action, engine, stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT, env=env, cwd=str(SCRIPT.parent), limit=1 << 20,
                **({"creationflags": 0x08000000} if sys.platform == "win32" else {"start_new_session": True}))
            if self.cancelled:                             # pressed before there was anything to stop
                await self._kill()
            ok = False
            async for raw in self._proc.stdout:
                line = raw.decode("utf-8", "replace").strip()
                try:
                    message = json.loads(line)
                except ValueError:
                    message = {"log": line}
                if not isinstance(message, dict):
                    continue
                if "stage" in message:
                    self.stage = message
                if message.get("log"):
                    self.log.append(str(message["log"]))
                if message.get("error"):
                    self.error = str(message["error"])
                ok = ok or bool(message.get("ok"))
            await self._proc.wait()
            if not ok and not self.error and not self.cancelled:
                self.error = "The installer stopped unexpectedly. The log below has the details."
        except OSError as e:
            self.error = f"The installer could not start: {e}"
        finally:
            self.running, self._proc = False, None
            if not self.cancelled:
                _remember("")
            bus.publish("voice.changed", {}, actor="desktop")        # the bar can start (or must stop) listening for the wake phrase
            wake_ear.ear.close()                           # the next sentence loads what is there now
            (log.warning if self.error else log.info)("speech engine %s %s: %s", engine, action,
                                                      self.error or ("cancelled" if self.cancelled else "done"))

    async def cancel(self, resume: bool = False) -> None:
        """resume: Slipstream is closing, so the download goes on at the next start."""
        if not resume:
            _remember("")
        if self.running:
            self.cancelled = True
            await self._kill()
            if self._task:
                await asyncio.wait({self._task}, timeout=10)

    async def _kill(self) -> None:
        """The installer and what it started (pip, the test)."""
        proc = self._proc
        if not proc or proc.returncode is not None:
            return
        if sys.platform == "win32":
            await asyncio.to_thread(subprocess.run, ["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True,
                                    creationflags=0x08000000, check=False)
        else:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass


job = Job()


def _remember(engine: str) -> None:
    """The engine being installed, for resume()."""
    db.execute("INSERT OR REPLACE INTO app_settings (key, value) VALUES ('engine_installing', ?)", [engine])


async def resume() -> None:
    """Go on with an installation that a restart interrupted (setup restarts the service when phone access changes)."""
    row = db.get("app_settings", "key", "engine_installing")
    if row and row["value"] in speech_engines.registry():
        if speech_engines.state(row["value"])["state"] == "installed":
            _remember("")
        else:
            await job.start(Action.install, row["value"])


def effective() -> str:
    """What really turns speech into text on this PC now: an engine here, "cloud", or "" when nothing can."""
    from . import voice
    prefs, here = ui_prefs.get(), speech_engines.installed()
    if prefs["stt_engine"] != "cloud" and wake_ear.installed():
        if prefs["stt_engine"] in here:
            return prefs["stt_engine"]
        return next((e for e in here if prefs["stt_fallback"]), "")
    if prefs["stt_engine"] != "cloud" and speech_engines.was_installed():
        return ""                                          # damaged or being repaired: never online instead
    return "cloud" if voice.configured() else ""


def overview() -> dict:
    place = speech_engines.home()
    exists = next((p for p in (place, *place.parents) if p.exists()), place)
    out = []
    for name, engine in speech_engines.registry().items():
        out.append({"id": name, **{k: engine[k] for k in ("name", "model", "by", "licence", "languages", "note")},
                    "size_mb": round(sum(f["size"] for f in engine["files"]) / 1e6), **speech_engines.state(name),
                    "runtime": speech_engines.runtime_ready(engine["package"])})
    prefs = ui_prefs.get()
    return {"engines": out, "job": job.view(), "selected": prefs["stt_engine"], "fallback": prefs["stt_fallback"],
            "effective": effective(), "using": wake_ear.ear.using, "runtime_mb": 410,
            "free_mb": shutil.disk_usage(exists).free // (1 << 20)}


# ---- routes -------------------------------------------------------------------------------------------------------------------
router = APIRouter(prefix="/api/v1/speech/engines")


@router.get("")
def engines_get(request: Request):
    guard(request)
    return overview()


@router.get("/log")
def engines_log(request: Request):
    guard(request)
    return {"log": list(job.log)}


@router.post("/cancel")
async def engines_cancel(request: Request):
    guard(request)
    await job.cancel()
    return overview()


class Run(BaseModel):
    then: str | None = None       # uninstalling the engine in use: what to use instead ("cloud" or another engine)


@router.post("/{engine}/{action}", status_code=202)
async def engines_run(request: Request, engine: str, action: Action, body: Run | None = None):
    guard(request)
    if engine not in speech_engines.registry():
        raise HTTPException(404, "No such speech engine.")
    if action is Action.uninstall and not job.running and ui_prefs.get()["stt_engine"] == engine:
        # never a silent change, least of all to a service that hears the recordings
        others = [e for e in speech_engines.installed() if e != engine] + ["cloud"]
        if not body or body.then not in others:
            raise HTTPException(409, "This engine is in use. Choose what to use instead first.")
        ui_prefs.save({"stt_engine": body.then})
    await job.start(action, engine)
    return overview()
