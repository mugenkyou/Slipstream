"""The one place that decides how dangerous an action is, and whether it may run.

    classify(tool, args, context) -> Classification      what could this do?
    Classification.decision       -> ALLOW / APPROVE / REFUSE
    await authorize(tool, args)   -> the frozen arguments to execute, or raise Refused

Who calls it: `mcp_tools.traced` (every registered tool: agent loop, router, /mcp clients), `mcp_hub` (pc_* and other
outside MCP servers) and the role agents at the point where they click, type or send. Approval cards are Slipstream's
own (`approvals.request`); there is no second approval store.

Rules that hold everywhere: unknown is never safe; credential typing or transmission is refused and an approval cannot
change that; what is approved is exactly what runs.

Clicks and keys are judged from a Windows-MCP snapshot; "Sort order" and "PIN code" are not treated as risky."""
from __future__ import annotations

import copy
import hashlib
import json
import re
import time
from dataclasses import dataclass
from enum import Enum
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict

from . import redact
from .events import current_task  # re-exported: agent and tools set it through risk


class Risk(str, Enum):
    READ = "read"                   # looks, changes nothing
    REVERSIBLE = "reversible"       # easy to undo, stays on the user's devices: open an app, scroll, hover
    STATE_CHANGE = "state_change"   # changes Slipstream's own data or app settings: reminders, memory, profile
    OUTBOUND = "outbound"           # reaches another person or publishes: send, post, submit, call
    FINANCIAL = "financial"         # moves or commits money
    DESTRUCTIVE = "destructive"     # deletes, overwrites, kills, installs, or runs arbitrary code
    CREDENTIAL = "credential"       # types or transmits a password, OTP, key or card number


class Decision(str, Enum):
    ALLOW = "allow"
    APPROVE = "approval_required"
    REFUSE = "refused"


_NEEDS_APPROVAL = {Risk.OUTBOUND, Risk.FINANCIAL, Risk.DESTRUCTIVE}
_SEVERITY = list(Risk)


class ToolMeta(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    risk_class: Risk
    timeout_s: float = 25
    cancellable: bool = False       # may be cancelled mid-way without leaving half an effect
    idempotent: bool = False        # running twice equals running once
    audit: bool = True
    transmits: bool = False         # its arguments leave this machine or get typed somewhere: scan them for secrets
    delegates: bool = False         # its arguments are instructions another agent will carry out
    sink_gated: bool = False        # asks for approval itself, later, with the exact final content


def _read(**kw) -> ToolMeta:
    return ToolMeta(risk_class=Risk.READ, cancellable=True, idempotent=True, **kw)


def _open(**kw) -> ToolMeta:
    return ToolMeta(risk_class=Risk.REVERSIBLE, **kw)


def _change(**kw) -> ToolMeta:
    return ToolMeta(risk_class=Risk.STATE_CHANGE, **kw)


TOOLS: dict[str, ToolMeta] = {
    **{n: _read() for n in ("my_devices", "pending_tasks", "about_me", "ask_memory", "whats_due", "session_recap",
                            "task_status", "recent_activity", "my_calendar", "read_inbox", "list_schedules",
                            "read_phone_screen", "look_at_screen", "market_today", "groww_portfolio", "groww_price", "groww_orders")},
    **{n: _read(transmits=True) for n in ("youtube_link", "search_web", "world_news", "read_page")},
    **{n: _open(transmits=True) for n in ("play_latest_video", "play_video", "nearby", "open_site", "open_on_phone",
                                          "send_link_to_laptop", "send_link_to_phone")},
    **{n: _open(transmits=True, delegates=True) for n in ("do_on_device", "open_on_laptop", "browse_in_background",
                                                          "do_on_phone", "run_task", "schedule_task",
                                                          "drive_pc_app")},
    **{n: _open() for n in ("do_pending_tasks", "summarize_inbox", "ask_user", "open_windows_side_by_side",
                            "arrange_windows", "open_app", "window")},
    **{n: _change() for n in ("add_todo", "update_about_me", "answer_approval", "remember", "update_profile",
                              "update_memory", "add_reminder", "reschedule", "change_calendar_item", "cancel_schedule")},
    "message_someone": ToolMeta(risk_class=Risk.OUTBOUND, transmits=True, delegates=True, sink_gated=True),
    "groww_place_order": ToolMeta(risk_class=Risk.FINANCIAL, sink_gated=True),
    "groww_cancel_order": ToolMeta(risk_class=Risk.FINANCIAL, sink_gated=True),
}


@dataclass(frozen=True)
class Classification:
    tool: str
    risk: Risk
    reason: str
    known: bool = True
    message: bool = False           # only sends a chat message or mail: free when the user switched that approval off

    @property
    def decision(self) -> Decision:
        if self.risk is Risk.CREDENTIAL:
            return Decision.REFUSE
        if self.message and not ask_before_messages():
            return Decision.ALLOW
        return Decision.APPROVE if self.risk in _NEEDS_APPROVAL or not self.known else Decision.ALLOW


def ask_before_messages() -> bool:
    """Settings > Privacy and data: does sending a message wait for the user's Yes? On until they switch it off."""
    from . import ui_prefs
    return ui_prefs.get()["approve_messages"]


class Refused(Exception):
    """The action must not run. str(e) is safe to show the user and the model."""

    def __init__(self, message: str, decision: str = "refused"):
        super().__init__(message)
        self.decision = decision

    def reply(self) -> str:
        return json.dumps({"status": "cancelled" if self.decision != "refused" else "refused", "message": str(self)},
                          ensure_ascii=False)


# ---- credentials ---------------------------------------------------------------------------------------------------
_CRED_FIELD = re.compile(r"pass(?:word|code|wd)\b|\bpwd\b|\botp\b|one[- ]time|\bcvv\b|\bcvc\b|card ?number|"
                         r"\bpin\b(?![ _-]?code)|api[ _-]?key|secret|access ?token|verification code", re.I)
_CRED_ORDER = re.compile(r"\b(?:type|enter|fill|input|paste|put|give|send|share|forward|email(?= (?:my|the|your)\b))\b[^.!?\n]{0,40}?"
                         r"\b(?:password|passcode|otp|cvv|upi pin|atm pin|api[ _-]?key|card number)\b", re.I)
_REFUSE_TEXT = ("Slipstream does not type or send passwords, OTPs, PINs, keys or card numbers, even with approval. "
                "Please do that part yourself.")


def credential_field(label: str) -> bool:
    return bool(_CRED_FIELD.search(label or ""))


def _secret_in(args: dict) -> bool:
    return any(redact.looks_secret(v) for v in args.values() if isinstance(v, (str, list, dict)))


# ---- what a button or a key does -----------------------------------------------------------------------------------
_HARMLESS = re.compile(r"\b(?:sort order|order by|in order|format painter|send to back|bring to front)\b", re.I)
_FINANCIAL = re.compile(r"\b(?:buy|pay(?:ment)?|purchase|place order|order now|checkout|check out|transfer|withdraw|"
                        r"deposit|donate|subscribe|book now|confirm booking|pagar|payer|bezahlen|comprar)\b|भुगतान|చెల్లించ|支付|购买", re.I)
_DESTRUCTIVE = re.compile(r"\b(?:delete|remove|erase|format|uninstall|install|empty recycle|reset|sign ?out|log ?out|"
                          r"shut ?down|restart|turn off|discard|wipe|"
                          r"trash|eliminar|borrar|supprimer|löschen|excluir|elimina)\b|^close(?: tab| window)?$"
                          r"|हटाए|हटाएं|मिटा|తొలగించ|删除|削除", re.I)
_OUTBOUND = re.compile(r"\b(?:send|post|publish|submit|reply|tweet|comment|share|confirm|accept|agree|allow|grant|"
                       r"call|book|order|yes|approve|apply|sign ?up|register|unsubscribe|paper ?(?:plane|airplane)|enviar|envoyer|senden|invia)\b"
                       r"|भेज|పంపు|发送|送信", re.I)
_YES_BUTTONS = {"ok", "continue", "proceed"}
_SEARCH_BOX = re.compile(r"search|address|find|filter|url|go to", re.I)
_CHAT_BOX = re.compile(r"messag|chat|reply|comment|compose|post|tweet|send", re.I)
_TEXT_BOXES = {"edit", "document", "combo box", "combobox"}
_RISKY_KEYS = {"alt+f4", "ctrl+w", "ctrl+shift+w", "shift+delete", "delete", "ctrl+shift+delete", "ctrl+alt+delete",
               "win+l", "ctrl+d"}
_KEY_ALIASES = {"control": "ctrl", "del": "delete", "return": "enter", "windows": "win"}
_MODIFIERS = ("ctrl", "shift", "alt", "win")
_NO_SEND_APPS = re.compile(r"\bcalculator\b", re.I)
# Where "Send" can only mean a message (window title or Android package). Elsewhere it may send money or a form.
_MESSAGE_APPS = re.compile(r"whatsapp|telegram|gmail|android\.gm\b|outlook|slack|discord|microsoft teams|"
                           r"messenger|apps\.messaging|thunderbird", re.I)
_MESSAGE_SITES = {"web.whatsapp.com": "whatsapp", "mail.google.com": "gmail", "web.telegram.org": "telegram",
                  "outlook.live.com": "outlook", "outlook.office.com": "outlook", "app.slack.com": "slack",
                  "discord.com": "discord", "teams.microsoft.com": "microsoft teams", "www.messenger.com": "messenger"}
_BROWSER = re.compile(r"\b(?:chrome|chromium|edge|brave|firefox|opera|vivaldi)\b", re.I)     # its title is whatever the page says
_SEND = re.compile(r"\b(?:send|reply)\b|भेज|పంపు", re.I)
_MONEY = re.compile(r"money|amount|\bupi\b|\bcash\b|₹|\$|\brs\b", re.I)
_MESSAGE_BOX = re.compile(r"messag|chat|reply|compose", re.I)


def normalize_combo(combo: str) -> str:
    """'Control + Del', 'f4+alt' -> one spelling, so a different spelling never skips the check."""
    keys = [_KEY_ALIASES.get(k.strip(), k.strip()) for k in combo.lower().split("+") if k.strip()]
    mods = sorted((k for k in keys if k in _MODIFIERS), key=_MODIFIERS.index)
    return "+".join(mods + [k for k in keys if k not in _MODIFIERS])


def _message_app(app: str) -> bool:
    return bool(_MESSAGE_APPS.search(app)) and not _BROWSER.search(app)


def message_site(url: str) -> str:
    """The messaging app at this address, by its exact host (whatsapp.evil.com is not WhatsApp), else ""."""
    link = urlsplit(url)
    return _MESSAGE_SITES.get(link.hostname or "", "") if link.scheme == "https" else ""


def label_risk(label: str, control_type: str = "", app: str = "") -> Classification:
    """Clicking or tapping this. A text box only takes focus; an unnamed button could be anything."""
    name = (label or "").strip()
    if control_type.lower() in _TEXT_BOXES:
        return Classification("click", Risk.REVERSIBLE, "focusing a text box")
    if not name:
        return Classification("click", Risk.OUTBOUND, "an unnamed control: what it does is unknown", known=False)
    words = _HARMLESS.sub(" ", name)
    for pattern, risk, why in ((_FINANCIAL, Risk.FINANCIAL, "may spend money"),
                               (_DESTRUCTIVE, Risk.DESTRUCTIVE, "may delete, install or close something"),
                               (_OUTBOUND, Risk.OUTBOUND, "may send, post or submit")):
        if pattern.search(words):
            message = bool(risk is Risk.OUTBOUND and _message_app(app) and _SEND.search(words)
                           and not _MONEY.search(words) and not _OUTBOUND.search(_SEND.sub(" ", words)))
            return Classification("click", risk, f"the button “{name[:60]}” {why}", message=message)
    return Classification("click", Risk.REVERSIBLE, "an ordinary control")


def enter_risk(field: str, control_type: str = "", window: str = "", app: str = "") -> Classification:
    """Pressing Enter here. Only a positively identified search or address box (or Calculator) is free."""
    name = (field or "").strip()
    if _NO_SEND_APPS.search(window or ""):
        return Classification("enter", Risk.REVERSIBLE, "Enter in the calculator")
    # "Search or start new chat" is a search box; "Message to search team" is not
    if name and (name.lower().startswith(("search", "address")) or (_SEARCH_BOX.search(name) and not _CHAT_BOX.search(name))):
        return Classification("enter", Risk.REVERSIBLE, "Enter in a search or address box")
    where = f"in “{name[:60]}”" if name else "with no known text box in focus"
    return Classification("enter", Risk.OUTBOUND, f"Enter {where} may send, post or run what is typed",
                          known=bool(name), message=bool(_message_app(app) and _MESSAGE_BOX.search(name)
                                                         and not _MONEY.search(name)))


def is_submit(combo: str) -> bool:
    """Any spelling of Enter, with or without modifiers (numpadenter, kp_enter, shift+return), or Alt+S."""
    keys = normalize_combo(combo).split("+")
    return keys == ["alt", "s"] or any("enter" in k or k == "return" for k in keys)


def _worst(tool: str, found: list[Classification]) -> Classification:
    top = max(found, key=lambda c: (c.decision is Decision.REFUSE, c.decision is Decision.APPROVE,
                                    _SEVERITY.index(c.risk)))
    return Classification(tool, top.risk, top.reason, top.known, top.message)


# ---- Windows-MCP ---------------------------------------------------------------------------------------------------
_WINDOW = re.compile(r'^window "(.*)"$')
_ROW = re.compile(r'^[├└]── \((-?\d+),(-?\d+)\) (.+?) "(.*)"  \[action: [^\]]*\](.*)$')


@dataclass(frozen=True)
class Element:
    x: int
    y: int
    type: str
    name: str
    window: str
    password: bool = False
    focused: bool = False
    value: str | None = None          # what a field or list shows; None = not readable
    enabled: bool = True
    checked: bool | None = None       # checkbox, radio, toggle, tab
    automation_id: str = ""
    bounds: tuple[int, int, int, int] | None = None


class Screen:
    """What the last pc_snapshot showed, in the order it was printed (which is the order label numbers refer to)."""

    def __init__(self) -> None:
        self.elements: list[Element] = []
        self.focus: Element | None = None          # the field the next Enter would go to
        self.read_at = 0.0                         # 0 = stale: something acted since the last reading

    def stale(self) -> bool:
        return time.monotonic() - self.read_at > SCREEN_FRESH_S

    def read(self, text: str) -> None:
        window, found = "", []
        for line in text.splitlines():
            if m := _WINDOW.match(line):
                window = m.group(1)
            elif m := _ROW.match(line):
                found.append(Element(int(m[1]), int(m[2]), m[3], m[4], window, "[password]" in m[5], "[focused]" in m[5]))
        previous = self.focus
        self.elements = found                       # a reading with no rows means we know nothing, not the old list
        self.focus = next((e for e in found if e.focused), previous if previous in found else None)
        self.read_at = time.monotonic()

    def at(self, label=None, loc=None) -> Element | None:
        if isinstance(label, int) and 0 <= label < len(self.elements):
            return self.elements[label]
        if isinstance(loc, str):
            try:
                loc = json.loads(loc)
            except ValueError:
                return None
        if isinstance(loc, (list, tuple)) and len(loc) == 2:
            near = [e for e in self.elements if abs(e.x - loc[0]) <= 4 and abs(e.y - loc[1]) <= 4]
            if near:                                # several on one spot: judge by the most dangerous
                return max(near, key=lambda e: _SEVERITY.index(label_risk(e.name, e.type).risk))
        return None


SCREEN_FRESH_S = 20
PC_INPUT = {"Click", "Type", "Shortcut", "Move", "MultiSelect", "MultiEdit"}


def classify_pc(real: str, args: dict, screen: Screen) -> Classification:
    """A Windows-MCP tool call. `real` is the server's own tool name."""
    def out(risk: Risk, reason: str, known: bool = True) -> Classification:
        return Classification(f"pc_{real.lower()}", risk, reason, known)

    mode = str(args.get("mode", "")).lower()
    if _secret_in(args):
        return out(Risk.CREDENTIAL, "the arguments contain a key, password, OTP or card number")
    if real in ("Snapshot", "Screenshot"):
        return (out(Risk.DESTRUCTIVE, "saves a file, which may overwrite one") if args.get("save_path")
                else out(Risk.READ, "reads the screen"))
    if real in ("Wait", "WaitFor", "DisplayInventory", "Scrape", "ControlStatus"):
        return out(Risk.READ, "reads only")
    if real in ("Scroll", "Notification"):
        return out(Risk.REVERSIBLE, "changes nothing")
    if real == "PowerShell":
        return out(Risk.DESTRUCTIVE, "runs a command that can do anything")
    if real == "FileSystem":
        return (out(Risk.READ, "reads files") if mode in ("read", "list", "search", "info")
                else out(Risk.DESTRUCTIVE, f"file {mode or 'change'}"))
    if real == "Registry":
        return (out(Risk.READ, "reads the registry") if mode in ("get", "list")
                else out(Risk.DESTRUCTIVE, f"registry {mode or 'change'}"))
    if real == "Process":
        return out(Risk.READ, "lists processes") if mode == "list" else out(Risk.DESTRUCTIVE, "ends a process")
    if real == "Clipboard":
        return out(Risk.READ, "reads the clipboard") if mode == "get" else out(Risk.REVERSIBLE, "sets the clipboard")
    if real == "App":
        if mode in ("", "launch", "switch", "resize") and not (args.get("executable") or args.get("args")):
            return out(Risk.REVERSIBLE, "opens or arranges an app")
        return out(Risk.DESTRUCTIVE, "runs a program with its own arguments")
    if real == "Move":
        return (out(Risk.DESTRUCTIVE, "drag and drop can move or delete things") if args.get("drag") not in (None, False, "false")
                or args.get("from_loc") else out(Risk.REVERSIBLE, "moves the pointer"))
    if real == "Click":
        if args.get("clicks") == 0 or args.get("button") in ("right", "middle"):
            return out(Risk.REVERSIBLE, "hover or menu only")
        el = screen.at(args.get("label"), args.get("loc"))
        if el is None:
            return out(Risk.OUTBOUND, "the click target is not a known element", known=False)
        found = [label_risk(el.name, el.type, el.window)]
        if el.name.strip().lower() in _YES_BUTTONS:          # "OK" means whatever its dialog is asking
            found.append(label_risk(el.window))
        return _worst("pc_click", found)
    if real == "Type":
        el = screen.at(args.get("label"), args.get("loc"))
        if el and (el.password or credential_field(el.name)):
            return out(Risk.CREDENTIAL, "typing into a password, PIN or code field")
        text, enter = str(args.get("text", "")), args.get("press_enter") in (True, "true", "True")
        typing = (enter_risk(el.name if el else "", el.type if el else "", *[el.window if el else ""] * 2) if enter or "\n" in text
                  else out(Risk.REVERSIBLE, "types without submitting") if el
                  else out(Risk.STATE_CHANGE, "typing into an unrecognised field", known=False))
        return _worst("pc_type", [typing] + _click_first(el))
    if real == "Shortcut":
        combo = normalize_combo(str(args.get("shortcut", "")))
        if combo in _RISKY_KEYS:
            return out(Risk.DESTRUCTIVE, f"{combo} can close or delete things")
        if combo == "space":
            f = screen.focus
            if not f:
                return out(Risk.OUTBOUND, "Space can activate the focused control", known=False)
            return _worst("pc_shortcut", [label_risk(f.name, f.type), label_risk(f.window)]
                          if f.name.lower() in _YES_BUTTONS else [label_risk(f.name, f.type)])
        if is_submit(combo):
            f = screen.focus
            return _worst("pc_shortcut", [enter_risk(f.name if f else "", f.type if f else "", *[f.window if f else ""] * 2)])
        return (out(Risk.REVERSIBLE, "an ordinary shortcut") if combo
                else out(Risk.OUTBOUND, "no readable key combination", known=False))
    if real == "MultiSelect":
        picks = [screen.at(label=v) for v in _listed(args.get("labels"))] + [screen.at(loc=v) for v in _listed(args.get("locs"))]
        return _worst("pc_multiselect", [label_risk(e.name, e.type) if e else label_risk("") for e in picks] or [label_risk("")])
    if real == "MultiEdit":
        rows = [(screen.at(label=r[0]), str(r[-1])) for r in _listed(args.get("labels")) if isinstance(r, list) and r]
        rows += [(screen.at(loc=r[:2]), str(r[-1])) for r in _listed(args.get("locs")) if isinstance(r, list) and len(r) > 2]
        if any(e and (e.password or credential_field(e.name)) for e, _ in rows):
            return out(Risk.CREDENTIAL, "typing into a password, PIN or code field")
        if not rows or any(e is None or "\n" in t for e, t in rows):
            return out(Risk.OUTBOUND, "editing fields that could not be identified or that submit", known=False)
        return _worst("pc_multiedit", [out(Risk.REVERSIBLE, "fills fields without submitting")]
                      + [c for e, _ in rows for c in _click_first(e)])
    return out(Risk.DESTRUCTIVE, f"unrecognised PC tool {real}", known=False)


def _click_first(el: "Element | None") -> list[Classification]:
    """Typing at an element clicks it first: on anything but a text box, that click is judged like any other."""
    return [label_risk(el.name, el.type)] if el and el.type.lower() not in _TEXT_BOXES else []


def _listed(value) -> list:
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return []
    return value if isinstance(value, list) else []


# ---- registered tools ----------------------------------------------------------------------------------------------
_RUNS_CODE = (".exe", ".bat", ".cmd", ".com", ".scr", ".msi", ".ps1", ".vbs", ".vbe", ".js", ".jse", ".wsf", ".hta",
              ".reg", ".jar", ".py", ".pyw", ".cpl")


def opens_as_program(path: str) -> bool:
    """Would "opening" this file run it?"""
    return path.lower().rstrip(" .").endswith(_RUNS_CODE)


def classify(tool: str, args: dict, context: dict | None = None) -> Classification:
    """`context` may carry: declared (risk class named by an outside server's configuration)."""
    args, context = args or {}, context or {}
    meta = TOOLS.get(tool)
    if meta is None:
        if _secret_in(args):
            return Classification(tool, Risk.CREDENTIAL, "the arguments contain a secret", known=False)
        if context.get("declared"):
            return Classification(tool, Risk(context["declared"]), "declared in the server's configuration")
        return Classification(tool, Risk.DESTRUCTIVE, "no risk information for this tool", known=False)
    if meta.transmits and _secret_in(args):
        return Classification(tool, Risk.CREDENTIAL, "the arguments contain a key, password, OTP or card number")
    if meta.delegates and any(isinstance(v, str) and _CRED_ORDER.search(v) for v in args.values()):
        return Classification(tool, Risk.CREDENTIAL, "it asks for a password, OTP or key to be typed or sent")
    return Classification(tool, meta.risk_class, f"{tool.replace('_', ' ')} ({meta.risk_class.value})")


def classify_code_run(tool: str, task: str) -> Classification:
    """An agent that runs code of its own to reach a goal: it can do anything the user can, so it is never automatic."""
    if _CRED_ORDER.search(task) or redact.looks_secret(task):
        return Classification(tool, Risk.CREDENTIAL, "it asks for a password, OTP or key to be typed or sent")
    return Classification(tool, Risk.DESTRUCTIVE, "it runs code on this PC while reading untrusted web pages")


# ---- audit and approval --------------------------------------------------------------------------------------------


def audit(c: Classification, decision: str, *, summary: str, approver: str | None = None, ms: int = 0,
          task_id: str | None = None) -> None:
    from . import devices
    from .events import bus
    task_id = task_id or current_task.get()
    bus.publish("risk.decision", {"task_id": task_id, "device": devices.active() or "server", "tool": c.tool,
                                  "risk_class": c.risk.value, "decision": decision, "approver": approver,
                                  "duration_ms": ms, "result_summary": summary[:200]}, task_id=task_id, actor="risk")


def digest(tool: str, args: dict) -> str:
    return hashlib.sha256(json.dumps([tool, args], sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()


def pending_cards() -> list[str]:
    """Yes/No cards that something is actually waiting on."""
    from . import approvals, db
    rows = db.query("SELECT id FROM approvals WHERE status = 'pending' AND kind = 'approval'")
    return [r["id"] for r in rows if r["id"] in approvals._waiters]


def approval_pending() -> bool:
    """Is a Yes/No card on screen right now? Then nothing that clicks or types may run: it could press Yes itself."""
    return bool(pending_cards())                                    # a card nobody is waiting on can run nothing


def refuse(c: Classification, message: str = "") -> Refused:
    audit(c, Decision.REFUSE.value, summary=c.reason)
    return Refused(message or (_REFUSE_TEXT if c.risk is Risk.CREDENTIAL else f"Refused: {c.reason}."))


MAX_SHOWN = 4000


async def authorize(c: Classification, args: dict, *, application: str = "", target: str = "", title: str = "",
                    action_type: str = "", task_id: str | None = None) -> dict:
    """The arguments that may now be executed (a frozen copy, exactly what was shown), or raise Refused."""
    frozen = copy.deepcopy(args)
    if c.decision is Decision.REFUSE:
        raise refuse(c)
    if c.decision is Decision.ALLOW:
        audit(c, Decision.ALLOW.value, summary=c.reason, task_id=task_id)
        return frozen
    shown = json.dumps(frozen, ensure_ascii=False, default=str, indent=1)
    if len(shown) > MAX_SHOWN:                      # nobody can approve what they cannot read
        raise refuse(c, "Refused: the action is too long to show in full for approval.")

    from . import approvals
    from .groww import _anchor_task
    title = title or f"Approve: {c.tool}"
    task_id = task_id or current_task.get() or _anchor_task(title)
    audit(c, Decision.APPROVE.value, summary=c.reason, task_id=task_id)
    message = (f"Action: {c.tool}\nApplication: {application or 'Slipstream'}\nTarget: {target or 'not stated'}\n"
               f"Risk: {c.risk.value}\nWhy approval is needed: {c.reason}\n\n{shown}")
    try:
        decision = await approvals.request(
            task_id=task_id, agent_id=None, kind="approval", action_type=action_type or f"risk.{c.tool}", risk="high",
            title=title, target=target or application,
            payload={"message": message, "risk_class": c.risk.value, "reason": c.reason, "application": application,
                     "digest": digest(c.tool, frozen), "irreversible": True})
    except approvals.ApprovalRejected:
        audit(c, "expired", summary="no answer in time", task_id=task_id)
        raise Refused("The user did not answer in time, so nothing was done.", "expired") from None
    except BaseException:
        audit(c, "cancelled", summary="cancelled while waiting for approval", task_id=task_id)
        raise
    if not decision.get("approved"):
        audit(c, "rejected", summary="the user said no", approver="user", task_id=task_id)
        raise Refused("The user did not approve this, so nothing was done.", "rejected")
    audit(c, "approved", summary="approved", approver="user", task_id=task_id)
    return frozen
