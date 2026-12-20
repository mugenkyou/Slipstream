"""How the app looks, and the user's picture. Kept in app_settings, never in the profile: the profile goes into every prompt."""

from __future__ import annotations

import json
import re

from . import db

DEFAULTS = {"theme": "system", "density": "comfortable", "motion": "auto", "onboarded": False, "setup_step": "", "avatar_seed": "", "avatar_image": ""}
CHOICES = {"theme": ("light", "dark", "system"), "density": ("comfortable", "compact"), "motion": ("auto", "reduced")}
MAX_IMAGE = 400_000                                   # characters; the app sends a 256 px JPEG, far below this
_IMAGE = re.compile(r"data:image/(png|jpeg|webp);base64,[A-Za-z0-9+/=]+")


def get() -> dict:
    row = db.get("app_settings", "key", "ui_prefs")
    try:
        saved = json.loads(row["value"]) if row else {}
    except ValueError:
        saved = {}
    return {**DEFAULTS, **{k: v for k, v in saved.items() if k in DEFAULTS}}


def save(values: dict) -> dict:
    """Save the fields given. Raises ValueError on a value the app could not show."""
    out = get()
    for key, value in values.items():
        if key not in DEFAULTS or value is None:
            continue
        if key in CHOICES and value not in CHOICES[key]:
            raise ValueError(f"{key} must be one of {', '.join(CHOICES[key])}")
        if key == "onboarded":
            value = bool(value)
        elif not isinstance(value, str):
            raise ValueError(f"{key} must be text")
        elif key == "avatar_image" and value and (len(value) > MAX_IMAGE or not _IMAGE.fullmatch(value)):
            raise ValueError("The picture must be a small PNG, JPEG or WebP image.")
        elif key == "setup_step":
            value = value[:16]
        elif key == "avatar_seed":
            value = value[:64]
        out[key] = value
    db.execute("INSERT OR REPLACE INTO app_settings (key, value) VALUES (?, ?)", ["ui_prefs", json.dumps(out)])
    return out
