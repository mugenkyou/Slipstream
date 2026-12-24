"""Is each part usable right now, and if not, what is wrong, what stops working and what to do.

States: ready | not_configured | unavailable | degraded | needs_permission | needs_user_action | planned.
"Ready" means configured and not known to be failing; `validate()` is the only thing that calls a provider."""
from __future__ import annotations

import asyncio
import glob
import os

from .config import settings


def _item(id: str, state: str, problem: str = "", impact: str = "", action: str = "") -> dict:
    return {"id": id, "state": state, "problem": problem, "impact": impact, "action": action}


def _configured(id: str, ok: bool, problem: str, impact: str, action: str) -> dict:
    return _item(id, "ready") if ok else _item(id, "not_configured", problem, impact, action)


def _llm() -> dict:
    from .llm import llm
    health = [h for h in llm.health() if h["configured"]]
    if not health:
        return _item("llm", "not_configured", "No language model is connected.",
                     "Open-ended requests and agents are off; PC commands, reminders and links still work.",
                     "Add a key or a local model in Settings > AI and models.")
    if not any(h["available"] for h in health):
        return _item("llm", "unavailable", "Every configured model failed repeatedly.", "Open-ended requests fail.",
                     f"Check the connection and key; it is retried in {min(h['retry_in_s'] for h in health)} s.")
    if not health[0]["available"]:
        return _item("llm", "degraded", f"{health[0]['name']} keeps failing; a fallback is answering.",
                     "Answers may be slower or differ.", "Check that provider's key and address.")
    return _item("llm", "ready")


def _pc() -> dict:
    from . import mcp_hub
    status = mcp_hub.status().get(mcp_hub.PC_SERVER, {}).get("status", "off")
    if status == "ready":
        return _item("desktop_control", "ready")
    impact = "Slipstream cannot read or click inside other apps."
    if status == "off":
        return _item("desktop_control", "not_configured", "PC control is off.", impact, "Windows only: set PC_CONTROL=1.")
    if status == "starting":
        return _item("desktop_control", "degraded", "PC control is still starting.", impact, "Wait a moment.")
    return _item("desktop_control", "unavailable", str(status)[:200], impact, "Restart Slipstream; see slipstream.log.")


def _phone() -> dict:
    from . import phone
    status = phone.status()
    impact = "Actions on the phone wait until it is back."
    if not status.get("online"):
        return _item("android", "needs_user_action", "No phone is connected.", impact,
                     "Open Slipstream on the phone, on the same Wi-Fi, after scanning the QR.")
    if not (status.get("info") or {}).get("hands"):
        return _item("android", "needs_permission", "The accessibility service is off.", "Slipstream cannot tap on the phone.",
                     "Phone: Settings > Accessibility > Slipstream.")
    return _item("android", "ready")


def _browser() -> dict:
    """Found on disk, not launched: enough to say it is missing, not proof that it starts."""
    if settings.browser_mode != "local":
        return _item("browser", "ready")
    if os.name == "nt":
        from . import default_browser
        try:
            default_browser.chromium()
            return _item("browser", "ready")
        except default_browser.BrowserError as exc:
            return _item("browser", "unavailable", str(exc), "The browser agent cannot run.", default_browser.SETTINGS_HINT)
    local = os.environ.get("LOCALAPPDATA", "")
    roots = [os.environ.get("PLAYWRIGHT_BROWSERS_PATH", ""), local and os.path.join(local, "ms-playwright"),
             os.path.expanduser("~/.cache/ms-playwright"), os.path.expanduser("~/Library/Caches/ms-playwright")]
    if any(r and glob.glob(os.path.join(r, "chromium*")) for r in roots):
        return _item("browser", "ready")
    return _item("browser", "unavailable", "No Chromium was found.", "The browser agent cannot run.",
                 "Run: playwright install chromium")


def report() -> list[dict]:
    from . import instance_lock, keystore, voice
    speaks = voice.configured()
    items = [
        _llm(),
        _configured("speech_to_text", speaks, "No speech service key.", "You can type but not talk.",
                    "Add a Sarvam or OpenAI key in Settings > AI and models."),
        _configured("text_to_speech", speaks, "No speech service key.", "Replies are shown, not spoken by the server.",
                    "Add a Sarvam or OpenAI key in Settings > AI and models."),
        _item("memory", "ready"),
        _browser(),
        _pc(),
        _phone(),
        _configured("email", bool(settings.email_address and settings.email_password), "No mail account.",
                    "Reading and sending mail is off.", "Add the Gmail address and app password."),
        _configured("calendar", bool(settings.calendar_ics_url), "No calendar address.", "Calendar questions are off.",
                    "Add the private iCal address."),
        _item("research", "ready") if settings.tavily_api_key else
        _item("research", "degraded", "No search key.", "A basic web search is used.", "Add a Tavily key."),
    ]
    if problem := keystore.store_problem():
        items.append(_item("saved_keys", "needs_user_action", problem, "Keys saved in the app are not loaded.",
                           "Paste them again in Settings > AI and models; the unreadable file is kept, not deleted."))
    if instance_lock.secondary:
        items.append(_item("instance", "degraded", "Another Slipstream is using the same data folder.",
                           "This one does not fire reminders or recover interrupted work.", "Close the other one and restart."))
    return items


async def validate(timeout: float = 8) -> list[dict]:
    """One cheap authenticated call per configured model provider: reachable, key accepted, chosen models listed.
    Tool calling and vision are NOT tested here and are not claimed."""
    from .llm import llm

    async def one(p) -> dict:
        out = {"name": p.name, "reachable": None, "credentials_ok": None, "models": {}, "error": ""}
        if not hasattr(p, "model"):
            return out | {"error": "no cheap check for this provider"}
        wanted = {role: p.model(role) for role in ("smart", "fast")}
        try:
            page = await asyncio.wait_for(p._get().models.list(), timeout)
        except Exception as e:
            code = getattr(e, "status_code", None)          # an HTTP status means the server was reached
            kind = ("the key was refused" if code in (401, 403) else f"HTTP {code}" if code else
                    "could not reach the server")
            return out | {"reachable": bool(code), "credentials_ok": False if code in (401, 403) else None,
                          "models": {r: {"name": m, "listed": None} for r, m in wanted.items()}, "error": kind}
        listed = {m.id for m in page.data}
        return out | {"reachable": True, "credentials_ok": True,
                      "models": {r: {"name": m, "listed": m in listed} for r, m in wanted.items()}}

    return list(await asyncio.gather(*[one(p) for p in llm.providers if p.configured()]))
