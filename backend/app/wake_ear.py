"""Speech recognition on this computer for the bar and the web app: is this sentence meant for Slipstream, and what does it
say? Done by the voice add-on (desktop/voice, its own environment; engines in desktop/voice/stt.py), so ordinary talk near an
open microphone never reaches a hosted speech service. Without the add-on there is no hands-free listening, only tap-to-talk;
it never falls back to the cloud."""
from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import sys
from typing import NamedTuple

from . import speech_engines

log = logging.getLogger("slipstream.wake_ear")
FOLDER = speech_engines.CODE
QUIET_S = 600                    # nothing to listen to for this long: give its memory back
_SECRET = re.compile(r"KEY|TOKEN|SECRET|PASSWORD|CREDENTIAL", re.I)


class Heard(NamedTuple):
    text: str
    unsure: str = ""              # why the words cannot be trusted; "" when nothing looks wrong
    engine: str = ""              # the engine that really ran, which may not be the one chosen
    model: str = ""


class Unavailable(Exception):
    """Speech cannot be recognized on this computer."""


def installed() -> bool:
    """The programs that recognize speech are here. Which engines have their model too: speech_engines.installed()."""
    return speech_engines.runtime_ready()


class Ear:
    def __init__(self) -> None:
        self._proc: asyncio.subprocess.Process | None = None
        self._lock = asyncio.Lock()
        self._sleep: asyncio.TimerHandle | None = None
        self.using: dict = {}                              # engine, model and note (why it is not the chosen one)

    async def _start(self) -> asyncio.subprocess.Process:
        if self._proc and self._proc.returncode is None:
            return self._proc
        if not installed():
            raise Unavailable("The voice add-on is not installed.")
        env = {**{k: v for k, v in os.environ.items() if not _SECRET.search(k)}, "SLIPSTREAM_VOICE_HOME": str(speech_engines.home())}
        self._proc = await asyncio.create_subprocess_exec(
            str(speech_engines.venv_python()), str(FOLDER / "ear.py"), stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL, env=env, cwd=str(FOLDER),
            **({"creationflags": 0x08000000} if sys.platform == "win32" else {}))       # no console window
        return self._proc

    async def warm(self, engine: str, fallback: bool = True) -> None:
        """Load the engine now, so the first sentence does not wait for it."""
        await self.hear(b"", "", engine, fallback=fallback)

    async def hear(self, wav: bytes, nickname: str, engine: str, timeout: float = 0, fallback: bool = True) -> Heard:
        """The words in this recording, recognized on this computer."""
        async with self._lock:                             # one at a time: replies come back in order
            try:
                proc = await self._start()
                proc.stdin.write(json.dumps({"bytes": len(wav), "name": nickname, "engine": engine, "fallback": fallback}).encode() + b"\n" + wav)
                await proc.stdin.drain()
                # the first reply also loads the engine
                line = await asyncio.wait_for(proc.stdout.readline(), timeout or (60 if self.using else 180))
                reply = json.loads(line)
            except BaseException as e:                     # a cancelled request leaves its reply unread: start afresh
                self.close()
                if isinstance(e, (OSError, ValueError, asyncio.TimeoutError)):
                    log.warning("local speech recognition failed: %s", type(e).__name__)
                    raise Unavailable("Speech recognition on this computer stopped working.") from e
                raise
            self._rest()
            if reply.get("error"):
                raise Unavailable(reply["error"])
            using = {k: reply.get(k, "") for k in ("engine", "model", "note")}
            if using != self.using:
                self.using = using
                (log.warning if using["note"] else log.info)("speech recognition: using %(engine)s (%(model)s)" % using
                                                             + (f" instead of {engine}: {using['note']}" if using["note"] else ""))
            return Heard(reply["text"], reply.get("unsure", ""), using["engine"], using["model"])

    def _rest(self) -> None:
        if self._sleep:
            self._sleep.cancel()
        self._sleep = asyncio.get_running_loop().call_later(QUIET_S, self.close)

    def close(self) -> None:
        if self._sleep:
            self._sleep.cancel()
            self._sleep = None
        proc, self._proc, self.using = self._proc, None, {}
        if proc and proc.returncode is None:
            try:
                proc.kill()
            except ProcessLookupError:
                pass


ear = Ear()
