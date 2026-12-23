"""Pairing a device: a code in the QR that works once and for five minutes, exchanged for a token of the device's own.

The main access token never leaves this computer: it is in no QR and no paired phone. A device's token is stored only as a
hash, and disconnecting the device ends it at once. Devices signed in before this existed hold the main token; they keep
working and can only be signed out together, by changing it."""
from __future__ import annotations

import hashlib
import secrets
import threading
import time

from . import db

CODE_TTL_S = 300
MAX_CODES = 50                       # every time the QR is drawn makes one
_codes: dict[str, float] = {}        # hash of the code -> when it stops working; a restart forgets them all
_devices: dict[str, str] | None = None        # hash of the token -> device id
_lock = threading.Lock()


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def new_code() -> str:
    code, now = secrets.token_urlsafe(16), time.monotonic()
    with _lock:
        for old in [h for h, end in _codes.items() if end < now] + list(_codes)[:max(0, len(_codes) - MAX_CODES + 1)]:
            _codes.pop(old, None)
        _codes[_hash(code)] = now + CODE_TTL_S
    return code


def code_ok(code: str) -> bool:
    """Would it work now? Looking does not use it up, so a link preview cannot spend it."""
    with _lock:
        return _codes.get(_hash(code or ""), 0) > time.monotonic()


def _load() -> dict[str, str]:
    global _devices
    if _devices is None:
        db.execute("CREATE TABLE IF NOT EXISTS paired_devices (id TEXT PRIMARY KEY, token_hash TEXT, label TEXT, created_at REAL)")
        _devices = {r["token_hash"]: r["id"] for r in db.query("SELECT id, token_hash FROM paired_devices")}
    return _devices


def redeem(code: str, label: str) -> str:
    """The device's own token, or "" when the code is wrong, used or too old."""
    with _lock:
        if _codes.pop(_hash(code or ""), 0) <= time.monotonic():
            return ""
        devices, token, device = _load(), "d_" + secrets.token_urlsafe(32), db.new_id("dev")
        db.insert("paired_devices", {"id": device, "token_hash": _hash(token), "label": label[:80], "created_at": time.time()})
        devices[_hash(token)] = device
    return token


def device_of(token: str | None) -> str:
    """The paired device this token belongs to, or ""."""
    if not (token or "").startswith("d_"):
        return ""
    with _lock:
        return _load().get(_hash(token), "")


def active() -> set[str]:
    with _lock:
        return set(_load().values())


def disconnect(device: str) -> bool:
    with _lock:
        devices = _load()
        found = [h for h, d in devices.items() if d == device]
        for h in found:
            del devices[h]
        db.execute("DELETE FROM paired_devices WHERE id = ?", [device])
    return bool(found)
