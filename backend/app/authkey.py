"""The access token: made once on first start, then kept. Nobody has to type or copy it on this PC.

APP_TOKEN in the environment or .env wins. Otherwise it lives in DATA_DIR/token, readable only by this Windows user
(DPAPI) or this Unix user (mode 600), so the desktop app, the bar and the voice processes can read the same one.
Standard library only: the desktop app loads this file without the backend's packages."""
from __future__ import annotations

import base64
import os
import secrets
import sys
import time
from pathlib import Path


def dpapi(data: bytes, protect: bool) -> bytes:
    """Windows Data Protection: only this Windows user, on this PC, can read the result back."""
    import ctypes
    from ctypes import wintypes

    class Blob(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_char))]

    crypt32 = ctypes.windll.crypt32
    call = crypt32.CryptProtectData if protect else crypt32.CryptUnprotectData
    buf = ctypes.create_string_buffer(data, len(data))
    source, out = Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))), Blob()
    if not call(ctypes.byref(source), None, None, None, None, 0x1, ctypes.byref(out)):      # no UI
        raise ctypes.WinError()
    try:
        return ctypes.string_at(out.data, out.size)
    finally:
        ctypes.windll.kernel32.LocalFree.argtypes = [ctypes.c_void_p]
        ctypes.windll.kernel32.LocalFree(out.data)


def read(data_dir: Path) -> str:
    """The saved token, or "" when there is none or it cannot be read (another user, another PC, damaged)."""
    try:
        text = (Path(data_dir) / "token").read_text(encoding="ascii").strip()
        return dpapi(base64.b64decode(text), False).decode() if sys.platform == "win32" else text
    except (OSError, ValueError):
        return ""


def ensure(data_dir: Path) -> str:
    """The saved token, made first if needed. Safe when two processes start at once: the file is created exclusively."""
    path = Path(data_dir) / "token"
    path.parent.mkdir(parents=True, exist_ok=True)
    for _ in range(20):
        token = read(data_dir)
        if token:
            return token
        token = secrets.token_urlsafe(32)
        stored = base64.b64encode(dpapi(token.encode(), True)).decode() if sys.platform == "win32" else token
        try:
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            time.sleep(0.1)                    # the other process is still writing it
            continue
        with os.fdopen(fd, "w", encoding="ascii") as f:
            f.write(stored)
        return token
    path.replace(path.with_name(f"token.unreadable-{time.time_ns()}"))      # there for 2 s and still unreadable
    return ensure(data_dir)


if __name__ == "__main__":                 # open the web app on this PC, signed in: python -m app.authkey
    from app import default_browser
    from app.config import settings

    token = settings.app_token or ensure(settings.data_dir)
    default_browser.open_url(f"http://localhost:{settings.port}/app2/?token={token}")
