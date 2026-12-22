"""Connect outside MCP servers to Slipstream's agent. By default, on Windows: Windows-MCP, which lets Slipstream operate the PC itself
(open any app, read a window's buttons and fields, click, type, files, settings), not only a browser.

  PC_CONTROL=0                        switch PC control off (default on, Windows only, never under pytest)
  PC_CONTROL_COMMAND="uvx windows-mcp@0.9.1 serve"   how Windows-MCP is started (stdio); uv fetches Python 3.14 for it
  MCP_SERVERS_FILE=path.json          more servers: {"name": {"command": "...", "args": [...], "env": {...}, "prefix": "x_"}}
                                      (default: <DATA_DIR>/mcp_servers.json when it exists)

Each server runs in this module's own thread and event loop, so any part of the app (any loop) can call it.
Its tools join the agent's tool list as <prefix><tool name, lower case>: pc_click, pc_app, pc_snapshot, ...
Slipstream's own rule stays in code (risk.py): commands, file and registry writes, killing a process, running a program with
arguments, a Send/Buy/Delete click or an Enter that would send all wait for the user's Yes; silence cancels. Passwords and
codes are never typed. Another server's tools need a Yes too, unless its config names their risk:
  {"name": {"command": "...", "risk": {"search": "read"}}}
Windows-MCP's own countdown, overlay and stop-on-touch cover taking the mouse and keyboard."""
from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
import sys
import threading

from . import perception, risk
from .config import settings
from .redact import redact

from .pc import control, evidence, windows

log = logging.getLogger("slipstream.mcp_hub")

_loop: asyncio.AbstractEventLoop | None = None
_thread: threading.Thread | None = None
_sessions: dict = {}                       # server name -> mcp ClientSession
_tools: dict[str, tuple[str, str, dict]] = {}   # exposed name -> (server, real tool name, spec)
_status: dict[str, str] = {}               # server name -> starting | ready | error: ...
PC_SERVER = "pc"


def _under_tests() -> bool:
    return "pytest" in sys.modules or bool(os.getenv("PYTEST_CURRENT_TEST"))


def servers() -> dict[str, dict]:
    out: dict[str, dict] = {}
    if os.name == "nt" and os.getenv("PC_CONTROL", "1") != "0":
        launch = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "pc_control", "launch.py")
        # default: Windows-MCP through Slipstream's launcher (no text panel over the screen, the pointer glides to each click)
        cmd = (os.getenv("PC_CONTROL_COMMAND", "").split()
               or ["uvx", "--from", "windows-mcp@0.9.1", "python", launch, "serve"])
        out[PC_SERVER] = {"command": cmd[0], "args": cmd[1:], "prefix": "pc_",
                          "where": "On the user's Windows PC (Windows-MCP)"}
    path = os.getenv("MCP_SERVERS_FILE") or str(settings.data_dir / "mcp_servers.json")
    if os.path.isfile(path):
        try:
            for name, cfg in json.load(open(path, encoding="utf-8")).items():
                if isinstance(cfg, dict) and cfg.get("command"):
                    out[name] = cfg
        except Exception as e:
            log.warning("could not read %s: %s", path, e)
    return out


def start() -> None:
    """Start every configured server in the background. Safe to call twice; does nothing under tests."""
    global _loop, _thread
    if _thread is not None or _under_tests():
        return
    cfgs = servers()
    if not cfgs:
        return
    _loop = asyncio.new_event_loop()
    _thread = threading.Thread(target=_loop.run_forever, name="slipstream-mcp-hub", daemon=True)
    _thread.start()
    for name, cfg in cfgs.items():
        _status[name] = "starting"
        asyncio.run_coroutine_threadsafe(_serve(name, cfg), _loop)


async def _serve(name: str, cfg: dict) -> None:
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    params = StdioServerParameters(command=cfg["command"], args=list(cfg.get("args", [])),
                                   env={**os.environ, **{k: str(v) for k, v in (cfg.get("env") or {}).items()}})
    prefix = cfg.get("prefix", f"{name}_")
    where = cfg.get("where", f"Through the '{name}' MCP server")
    try:
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await asyncio.wait_for(session.initialize(), 600)     # first run: uv may download Python and the package
                listed = await session.list_tools()
                for t in listed.tools:
                    ann = getattr(t, "annotations", None)
                    spec = {"description": f"{where}: {(t.description or '').strip()}"[:1000],
                            "schema": t.input_schema or {"type": "object", "properties": {}},
                            "readonly": bool(getattr(ann, "read_only_hint", False))}
                    _tools[f"{prefix}{t.name.lower()}"] = (name, t.name, spec)
                _sessions[name] = session
                _status[name] = "ready"
                log.info("MCP server %s ready with %d tools", name, len(listed.tools))
                _stops[name] = asyncio.Event()
                await _stops[name].wait()                         # open for the app's lifetime, or until restart()
    except Exception as e:                                        # a missing uv, a crash: Slipstream keeps working without it
        _status[name] = f"error: {type(e).__name__}: {e}"[:300]
        log.warning("MCP server %s stopped: %s", name, e)
    finally:
        _sessions.pop(name, None)
        for k in [k for k, v in _tools.items() if v[0] == name]:
            _tools.pop(k, None)


_stops: dict[str, asyncio.Event] = {}
_BROKEN = ("AI control indicator failed", "CONTROL_UNAVAILABLE", "AI control indicator stopped")


async def restart(name: str, wait: float = 40) -> bool:
    """Stop one server and start it again (Windows-MCP stays broken after its on-screen indicator fails once)."""
    cfg = servers().get(name)
    if not cfg or _loop is None:
        return False
    log.warning("MCP server %s: restarting", name)
    ev = _stops.pop(name, None)
    if ev is not None:
        _loop.call_soon_threadsafe(ev.set)
    for _ in range(50):
        if name not in _sessions:
            break
        await asyncio.sleep(0.1)
    _status[name] = "starting"
    asyncio.run_coroutine_threadsafe(_serve(name, cfg), _loop)
    end = asyncio.get_running_loop().time() + wait
    while asyncio.get_running_loop().time() < end:
        if _status.get(name) == "ready" and name in _sessions:
            log.info("MCP server %s: back after restart", name)
            return True
        await asyncio.sleep(0.25)
    log.warning("MCP server %s: not back after %d s", name, wait)
    return False


def specs() -> dict[str, dict]:
    return {name: spec for name, (server, _, spec) in _tools.items() if server in _sessions}


def has(name: str) -> bool:
    return name in _tools and _tools[name][0] in _sessions


def is_pc_tool(name: str) -> bool:
    return name in _tools and _tools[name][0] == PC_SERVER


def status() -> dict[str, dict]:
    return {name: {"status": _status.get(name, "off"), "tools": sum(1 for v in _tools.values() if v[0] == name)}
            for name in set(_status) | set(servers())}


# ---- Slipstream's rule, decided in risk.py --------------------------------------------------------------------------
screen = risk.Screen()                      # what the last pc_snapshot showed: how a click or a label is judged


def _by_location(real: str, args: dict) -> dict:
    """Replace element label numbers with the spot the snapshot printed for them, so what is judged is what is clicked."""
    def spot(label) -> list[int]:
        el = screen.at(label=label)
        if el is None:
            raise risk.Refused("That element number is not on the last screen reading. Take a new pc_snapshot first.")
        return [el.x, el.y]

    out = dict(args)
    if real in ("Click", "Type", "Move", "Scroll") and out.get("label") is not None:
        out["loc"] = spot(out.pop("label"))
    elif real in ("MultiSelect", "MultiEdit") and out.get("labels") is not None:
        labels = risk._listed(out.pop("labels"))
        moved = [spot(v) for v in labels] if real == "MultiSelect" else [[*spot(r[0]), r[1]] for r in labels]
        out["locs"] = risk._listed(out.get("locs")) + moved
    return out


async def _gate(server: str, real: str, name: str, args: dict) -> dict:
    """The arguments that may run, or risk.Refused."""
    if server != PC_SERVER:
        declared = (servers().get(server) or {}).get("risk", {}).get(real)
        c = risk.classify(name, args, {"declared": declared})
        return await risk.authorize(c, args, application=f"the '{server}' MCP server", title=f"Run {name}?")
    if real in risk.PC_INPUT and risk.approval_pending():
        raise risk.Refused("An approval card is waiting. Nothing clicks or types until the user has answered it.")
    named = screen.at(label=args.get("label")) if args.get("label") is not None else None
    args = _by_location(real, args)                   # labels refer to the reading the model saw
    if real in risk.PC_INPUT and screen.stale():      # but the judgement is made on what is there now
        await _refresh(server)
        now = screen.at(loc=args.get("loc"))
        if named is not None and (now is None or (now.name, now.window) != (named.name, named.window)):
            raise risk.Refused("The screen changed since that element number was read. Take a new pc_snapshot.")
    c = risk.classify_pc(real, args, screen)
    el = screen.at(loc=args.get("loc"))
    mode = f" ({args['mode']})" if args.get("mode") else ""
    out = await risk.authorize(c, args, application=el.window if el else "", target=(el.name if el else "") or "This PC",
                               title=f"Run on your PC: {real}{mode}", action_type=f"pc.{real.lower()}")
    if c.decision is risk.Decision.APPROVE and el is not None and real in ("Click", "Type"):
        await _refresh(server)                                          # the screen may have moved while we waited
        now = screen.at(loc=out.get("loc"))
        if now is None or (now.name, now.window) != (el.name, el.window):
            raise risk.Refused("The screen changed after the user approved, so nothing was clicked or typed.")
    return out


_LOOK_ONLY = ("Snapshot", "Screenshot", "Wait", "WaitFor", "DisplayInventory", "Scrape", "ControlStatus")


async def _refresh(server: str) -> None:
    ok, text = await _send(server, "Snapshot", {"use_dom": False}, 25)
    screen.read(text if ok else "")


def _remember_screen(real: str, args: dict, text: str) -> None:
    if real == "Snapshot":
        screen.read(text)
        return
    if real in ("Wait", "WaitFor", "Screenshot"):
        return
    entered = args.get("press_enter") in (True, "true", "True") or "\n" in str(args.get("text", "")) \
        or (real == "Shortcut" and risk.is_submit(str(args.get("shortcut", ""))))
    if real in ("Click", "Type") and not entered:
        screen.focus = screen.at(loc=args.get("loc"))
    elif real != "Scroll":
        screen.focus = None                                    # something else moved the focus: unknown again
    screen.read_at = 0.0                                       # anything that acts may have changed the screen


def _takes_picture(server: str, real: str, args: dict) -> bool:
    """Windows-MCP's Snapshot reads controls through accessibility unless a picture is asked for."""
    return server == PC_SERVER and (real == "Screenshot" or real == "Snapshot" and (
        str(args.get("use_vision", "")).lower() == "true" or bool(args.get("save_path"))))


async def _send(server: str, real: str, args: dict, timeout: float) -> tuple[bool, str]:
    """(ok, text) from the server. Never raises."""
    with perception.looking() if _takes_picture(server, real, args) else contextlib.nullcontext():
        return await _exchange(server, real, args, timeout)


async def _exchange(server: str, real: str, args: dict, timeout: float) -> tuple[bool, str]:
    session = _sessions.get(server)
    if session is None or _loop is None:
        return False, json.dumps({"status": "unavailable", "message": f"PC control is not connected ({_status.get(server, 'off')})."})
    fut = asyncio.run_coroutine_threadsafe(session.call_tool(real, args), _loop)
    try:
        r = await asyncio.wait_for(asyncio.wrap_future(fut), timeout)
    except asyncio.TimeoutError:
        fut.cancel()
        return False, f"NOT CONFIRMED: {real} timed out after {int(timeout)} s. Already dispatched work may still complete. Do not repeat it."
    except Exception as e:                                  # the server crashed or the pipe broke: say so, never hang
        return False, f"ERROR: PC control failed on {real}: {type(e).__name__}: {e}"
    parts = []
    for c in r.content:
        kind = getattr(c, "type", "")
        if kind == "text":
            parts.append(c.text)
        elif kind == "image":
            parts.append("(you cannot see this picture; call look_at_screen to see the screen)")
    text = "\n".join(parts).strip()
    failed = bool(getattr(r, "is_error", False) or getattr(r, "isError", False))
    if failed:
        text = "ERROR: " + text
    return not failed, text or "(no output)"


async def call(name: str, args: dict, timeout: float = 120) -> str:
    """Restart a broken server, replaying only reads."""
    server, _, spec = _tools[name]
    text = await _call_once(name, args, timeout)
    if any(b in text for b in _BROKEN) and await restart(server) and (spec or {}).get('readonly') and not args.get('save_path'):
        text = await _call_once(name, args, timeout)
    return text


async def _controls() -> windows.Snapshot | None:
    """What the window in front shows right now, for telling whether an action changed it. None = could not read."""
    try:
        if not windows.available():
            return None
        snap = await asyncio.wait_for(windows.on_worker(windows.read), timeout=5)
        return snap if snap.elements else None
    except Exception:  # noqa: BLE001
        return None


def _live_target(snap, loc, judged):
    if (not snap or not judged or snap.partial or not loc or judged.window != snap.window
            or not isinstance(loc, (list, tuple)) or len(loc) != 2):
        raise risk.Refused("I couldn't verify the target. Read the window again.")
    matches = [e for e in evidence.controls(snap) if e.bounds and e.bounds[0] <= loc[0] < e.bounds[2]
               and e.bounds[1] <= loc[1] < e.bounds[3] and e.name == judged.name
               and e.type == judged.type.lower().replace(" ", "")]
    if (len(matches) != 1 or not matches[0].enabled or matches[0].password
            or len(evidence.candidates(snap, matches[0])) != 1):
        raise risk.Refused("The control changed or is ambiguous. Nothing was sent.")
    return matches[0]


async def _call_once(name: str, args: dict, timeout: float) -> str:
    if name not in _tools:
        return json.dumps({"status": "unavailable", "message": "PC control is restarting; try again in a moment."})
    server, real, _ = _tools[name]
    began = control.epoch()
    try:
        args = await _gate(server, real, name, args)
    except risk.Refused as e:
        return e.reply()
    import time
    from . import db, sessions
    from .events import bus
    sid, cid, t0 = sessions.current_id(), db.new_id("call"), time.perf_counter()
    public = {k: redact(str(v))[:200] if k not in ("text", "command", "locs") else "[private]"
              for k, v in (args or {}).items()}
    bus.publish("mcp.call", {"tool": name, "args": public, "call_id": cid,
                             "device": "desktop"}, actor="mcp", session_id=sid)
    check = server == PC_SERVER and real in ("Click", "Type", "Shortcut", "Scroll")
    before = after = target = None
    judged = screen.at(loc=args.get("loc")) if check else None
    try:
        if server == PC_SERVER and real not in _LOOK_ONLY:
            async with control.adrive(since=began):
                if real in ("MultiEdit", "MultiSelect"):
                    raise risk.Refused("Use one verified control at a time. Batch input can't be rechecked between actions.")
                if check:
                    before = await _controls()
                    if before is None:
                        raise risk.Refused("Cannot inspect the active window. No input was sent.")
                    if isinstance(before, windows.Snapshot):
                        if real in ("Click", "Type"):
                            loc = args.get("loc")
                            if isinstance(loc, str):
                                loc = json.loads(loc)
                            target = _live_target(before, loc, judged)
                            if real == "Type" and target.value != "":
                                raise risk.Refused("Use the app driver to edit existing or unreadable text without clearing it.")
                            if not windows._on_top(before.hwnd, *loc):
                                raise risk.Refused("Another window covers the target.")
                            if real == "Type" and (target.type not in ("edit", "document", "combobox")
                                                   or risk.credential_field(target.name)):
                                raise risk.Refused("This is not a verified text field.")
                        elif real == "Shortcut" and risk.is_submit(str(args.get("shortcut", ""))):
                            focused = next((e for e in before.elements if e.focused), None)
                            if (not focused or not screen.focus or focused.name != screen.focus.name or focused.password
                                    or before.window != screen.focus.window or focused.type != screen.focus.type
                                    or (focused.x, focused.y) != (screen.focus.x, screen.focus.y)):
                                raise risk.Refused("Cannot verify the submission field.")
                control.check()
                if real in risk.PC_INPUT and risk.approval_pending():
                    raise risk.Refused("A new approval appeared. Nothing was sent.")
                ok, text = await _send(server, real, args, timeout)
                if check and ok:
                    await asyncio.sleep(0.5)
                    after = await _controls()
        else:
            ok, text = await _send(server, real, args, timeout)
    except risk.Refused as e:
        ok, text = False, e.reply()
    except control.Stopped as e:
        ok, text = False, f"ERROR: {e}"
    if server == PC_SERVER:                       # a failed or timed-out action may still have acted
        _remember_screen(real, args, text if ok else "")
    unconfirmed = text.startswith("NOT CONFIRMED")
    if check and ok:
        confirmed = after is not None and before != after
        if isinstance(before, windows.Snapshot):
            kind = "key" if real == "Shortcut" else real.lower()
            confirmed, _ = evidence.effect(kind, before, after, target, args.get("text") or args.get("shortcut", ""))
            if args.get("press_enter"):
                confirmed = False
        unconfirmed = not confirmed
        if unconfirmed:
            text = "NOT CONFIRMED: input sent, effect unknown. Inspect before continuing. Do not repeat it.\n" + text
    text = redact(text)
    ms = round((time.perf_counter() - t0) * 1000)
    outcome = evidence.outcome(ok or unconfirmed, ok and not unconfirmed)
    bus.publish("mcp.result", {"tool": name, "call_id": cid, "outcome": outcome, "ok": ok and not unconfirmed,
                              "unconfirmed": unconfirmed, "ms": ms, "result": outcome if server == PC_SERVER else text[:600]},
                actor="mcp", session_id=sid)
    log.info("pc tool %s returned in %d ms (ok=%s, unconfirmed=%s)", name, ms, ok, unconfirmed)
    return text
