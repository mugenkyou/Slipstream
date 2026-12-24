"""What the Windows desktop app needs from the backend: its identity on /health, the app's own preferences
(first-run setup, phone access) and "start when I sign in". The window itself is desktop/shell.py.

Every route here works only from this computer's own pages: a phone or another website can never change them."""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import sys

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from . import slipstream
from .config import REPO_DIR, settings
from .events import bus
from .origin_guard import token_ok

VERSION = "1.0.1"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
APPROVED_KEY = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run"   # Task Manager's on/off
RUN_NAME = "Slipstream"
server = None            # the uvicorn server, set by main.run(), so the app can ask for a clean exit


def under_shell() -> bool:
    return os.getenv("SLIPSTREAM_SHELL") == "1"


def instance_id() -> str:
    """The same for the app and its backend (same data folder), so the app never adopts somebody else's server."""
    return hashlib.sha256(os.path.normcase(os.path.realpath(settings.data_dir)).encode()).hexdigest()[:16]


# ---- preferences: DATA_DIR/app.json, also read by desktop/shell.py -----------------------------------------------------
def prefs() -> dict:
    try:
        return json.loads((settings.data_dir / "app.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def onboarded() -> bool:
    """Setup was finished. A damaged preferences file counts as finished: it only exists after a setup was saved.
    A half-done setup (a key or a name saved, nothing finished) is shown again so it can be completed."""
    path = settings.data_dir / "app.json"
    saved = prefs()
    return bool(saved.get("onboarded")) if saved or not path.is_file() else True


def adopt_existing_install() -> None:
    """Upgrade: there is history but no preferences file, so this is not a first run. Setup itself creates no tasks."""
    from . import db
    if not (settings.data_dir / "app.json").is_file() and db.query("SELECT 1 FROM tasks WHERE source != 'system' LIMIT 1"):
        save_prefs(onboarded=True)


def save_prefs(**values) -> dict:
    path = settings.data_dir / "app.json"
    old = prefs()
    if path.is_file() and not old:                       # damaged: keep a copy before writing a new one
        old = {"onboarded": True}
        path.replace(path.with_name("app.unreadable.json"))
    out = {**old, **values}
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    tmp = settings.data_dir / "app.json.new"
    tmp.write_text(json.dumps(out, indent=2), encoding="utf-8")
    tmp.replace(settings.data_dir / "app.json")
    return out


# ---- start when I sign in (current user only, written only when the user chooses it) ----------------------------------
def startup_command() -> str:
    exe = REPO_DIR / "Slipstream.exe"                      # the installed app
    if exe.is_file():
        return f'"{exe}" --background'
    pythonw = REPO_DIR / "desktop" / ".venv" / "Scripts" / "pythonw.exe"
    return f'"{pythonw}" "{REPO_DIR / "desktop" / "launch_slipstream.pyw"}" --background'


def _read(key: str):
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as k:
            return winreg.QueryValueEx(k, RUN_NAME)[0]
    except OSError:
        return None


def autostart() -> dict:
    if sys.platform != "win32":
        return {"supported": False, "enabled": False, "blocked": False}
    registered, mark = _read(RUN_KEY) is not None, _read(APPROVED_KEY)
    blocked = registered and bool(mark) and bool(mark[0] & 1)       # odd first byte = switched off in Task Manager/Settings
    return {"supported": True, "enabled": registered and not blocked, "blocked": blocked}


def set_autostart(on: bool) -> dict:
    """Only ever called because the user pressed the switch. That choice also lifts an earlier Task Manager "off"."""
    if sys.platform != "win32":
        raise OSError("Windows only")
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
        if on:
            winreg.SetValueEx(k, RUN_NAME, 0, winreg.REG_SZ, startup_command())
        else:
            _delete(k)
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, APPROVED_KEY, 0, winreg.KEY_SET_VALUE) as k:
            _delete(k)
    except OSError:
        pass
    return autostart()


def _delete(key) -> None:
    import winreg
    try:
        winreg.DeleteValue(key, RUN_NAME)
    except FileNotFoundError:
        pass


# ---- routes ------------------------------------------------------------------------------------------------------------
router = APIRouter(prefix="/api/v1/desktop")


def guard(request: Request) -> None:
    loopback = {"localhost", "127.0.0.1", "::1"}
    local = request.client and request.client.host in loopback and request.url.hostname in loopback
    origin = request.headers.get("origin")
    if not local or (origin and origin != str(request.base_url).rstrip("/")):
        raise HTTPException(403, "Only the Slipstream app on this computer can do that.")
    if settings.app_token and not token_ok(request.headers.get("x-equal-token") or request.query_params.get("token")):
        raise HTTPException(401, "invalid or missing device token")


async def _online() -> bool:
    try:
        _, writer = await asyncio.wait_for(asyncio.open_connection("www.microsoft.com", 443), 3)
        writer.close()
        return True
    except Exception:
        return False


def _state() -> dict:
    from . import mcp_hub, phone, speech_engines, voice
    from .llm import llm
    pc = mcp_hub.status().get(mcp_hub.PC_SERVER, {}).get("status", "off")
    return {"shell": under_shell(), "version": VERSION, "onboarded": onboarded(),
            "lan": settings.host != "127.0.0.1", "lan_wanted": prefs().get("lan"), "port": settings.port,
            "data_dir": str(settings.data_dir), "installed": (REPO_DIR / "Slipstream.exe").is_file(), "autostart": autostart(),
            "llm": llm.active(), "voice": voice.configured() or bool(speech_engines.installed()), "pc_control": pc,
            "phone_online": bool(phone.status().get("online"))}


@router.get("")
async def state(request: Request):
    guard(request)
    return _state()


@router.get("/network")
async def network(request: Request):
    guard(request)
    return {"online": await _online()}


class Change(BaseModel):
    onboarded: bool | None = None
    autostart: bool | None = None
    lan: bool | None = None


@router.put("")
async def change(request: Request, body: Change):
    guard(request)
    if body.autostart is not None:
        try:
            set_autostart(body.autostart)
        except OSError as exc:
            raise HTTPException(503, f"Windows did not accept the startup setting: {exc}") from exc
    if body.onboarded is not None:
        save_prefs(onboarded=body.onboarded)
        bus.publish("voice.changed", {}, actor="desktop")         # the bar may listen for the wake phrase from now on
    if body.lan is not None:
        save_prefs(lan=body.lan)
        if under_shell() and body.lan != (settings.host != "127.0.0.1"):
            slipstream.queue_command({"cmd": "restart"})          # the app restarts the backend with the new address
    return _state()


@router.get("/permissions")
def permissions_get(request: Request):
    from . import permissions
    guard(request)
    return {"permissions": permissions.report()}


@router.post("/permissions/{name}/open")
def permissions_open(name: str, request: Request):
    from . import permissions
    guard(request)
    if name not in permissions.PAGES:
        raise HTTPException(404, "There is no Windows setting for that.")
    if sys.platform != "win32":
        raise HTTPException(409, "Windows only.")
    permissions.open_page(name)
    return {"ok": True}


class Command(BaseModel):
    cmd: str


@router.post("/command")
async def command(request: Request, body: Command):
    """Quit or restart, pressed inside the app: handed to the desktop app on its next heartbeat."""
    guard(request)
    if body.cmd not in ("quit", "restart"):
        raise HTTPException(422, "Unknown command.")
    if not under_shell():
        raise HTTPException(409, "Slipstream is not running as the desktop app.")
    slipstream.queue_command({"cmd": body.cmd})
    return {"ok": True}


@router.post("/shutdown")
async def shutdown(request: Request):
    guard(request)
    if server is None:
        raise HTTPException(409, "This server was not started by Slipstream.")
    server.should_exit = True
    return {"ok": True}
