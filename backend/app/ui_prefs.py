"""How the app looks, the user's picture, whether messages wait for a Yes, how the assistant is called and speaks, and this PC's
microphone and speech engine. Kept in app_settings, never in the profile: the profile goes into every prompt. Gender is only
stored: nothing reads it, so nothing can be concluded from it."""

from __future__ import annotations

import json
import re

from . import db, wake
from .config import settings

DEFAULTS = {"theme": "system", "density": "comfortable", "motion": "auto", "onboarded": False, "setup_step": "", "avatar_seed": "", "avatar_image": "",
            "approve_messages": True, "nickname": wake.DEFAULT, "greeting": wake.GREETING, "wake_slipstream": True, "wake_heard": "", "stt_engine": "whisper", "stt_fallback": True, "wake_enabled": True,
            "gender": "", "language": "auto", "reply_style": "balanced", "tts_voice": "", "tts_speed": 1.0, "mic_label": "", "screen_reading": ""}
CHOICES = {"theme": ("light", "dark", "system"), "density": ("comfortable", "compact"), "motion": ("auto", "reduced"),
           "gender": ("", "male", "female", "nonbinary", "undisclosed"), "language": ("auto", "en", "hi", "te"),
           "screen_reading": ("", "on", "off"),                   # "": not chosen, so VISION_CLOUD in .env decides
           "reply_style": ("short", "balanced", "detailed"),
           "stt_engine": ("moonshine", "whisper", "cloud")}       # speech to text; "cloud": the hosted service
MAX_IMAGE = 400_000                                   # characters; the app sends a 256 px JPEG, far below this
_IMAGE = re.compile(r"data:image/(png|jpeg|webp);base64,[A-Za-z0-9+/=]+")


def get() -> dict:
    row = db.get("app_settings", "key", "ui_prefs")
    try:
        saved = json.loads(row["value"]) if row else {}
    except ValueError:
        saved = {}
    out = {**DEFAULTS, **{k: v for k, v in saved.items() if k in DEFAULTS}}
    out["approve_messages"] = out["approve_messages"] is not False       # damaged: keep asking
    if out["stt_engine"] not in CHOICES["stt_engine"]:
        out["stt_engine"] = DEFAULTS["stt_engine"]
    try:
        out["nickname"] = wake.valid_nickname(out["nickname"])
    except ValueError:                                # damaged: the default still wakes it
        out["nickname"] = wake.DEFAULT
    try:
        out["greeting"] = wake.valid_greeting(out["greeting"])
    except ValueError:
        out["greeting"] = wake.GREETING
    return out


def screen_reading() -> bool:
    """May pictures of the screen go to an online AI service? The user's choice wins over VISION_CLOUD."""
    return {"on": True, "off": False}.get(get()["screen_reading"], settings.vision_cloud)


def called(prefs: dict | None = None) -> dict:
    """How the user calls Slipstream: the arguments of wake.after_wake and wake.command_from."""
    prefs = prefs or get()
    return {"nickname": prefs["nickname"], "greeting": prefs["greeting"], "slipstream": prefs["wake_slipstream"], "also": prefs["wake_heard"]}


def save(values: dict) -> dict:
    """Save the fields given. Raises ValueError on a value the app could not show."""
    out = get()
    for key, value in values.items():
        if key not in DEFAULTS or value is None:
            continue
        if key in CHOICES and value not in CHOICES[key]:
            raise ValueError(f"{key} must be one of {', '.join(CHOICES[key])}")
        if isinstance(DEFAULTS[key], bool):
            value = bool(value)
        elif key == "tts_speed":
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0.5 <= value <= 2:
                raise ValueError("The speaking speed goes from 0.5 to 2.")
        elif key == "nickname":
            value = wake.valid_nickname(value)
            if value.lower() != out["nickname"].lower() and "wake_heard" not in values:
                out["wake_heard"] = ""                       # these were for the old name
        elif key == "wake_heard":
            value = wake.valid_heard(value)
        elif key == "greeting":
            value = wake.valid_greeting(value)
        elif not isinstance(value, str):
            raise ValueError(f"{key} must be text")
        elif key == "avatar_image" and value and (len(value) > MAX_IMAGE or not _IMAGE.fullmatch(value)):
            raise ValueError("The picture must be a small PNG, JPEG or WebP image.")
        elif key == "setup_step":
            value = value[:16]
        elif key in ("avatar_seed", "tts_voice"):
            value = value[:64]
        elif key == "mic_label":
            value = value[:200]
        out[key] = value
    db.execute("INSERT OR REPLACE INTO app_settings (key, value) VALUES (?, ?)", ["ui_prefs", json.dumps(out)])
    return out
