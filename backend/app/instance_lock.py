"""Only one backend looks after a data folder. A second one (another port, same folder) would treat the first one's
running work as interrupted and resume it, and would fire every reminder twice.

An OS file lock: it is released when the process ends, however it ends, so a crash never leaves it stuck."""
from __future__ import annotations

import os

from .config import settings


secondary = False            # True once this process found another backend owning the folder


def acquire():
    """The open, locked file (keep it; close it to release), or None when another backend holds it."""
    global secondary
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    handle = open(settings.data_dir / "backend.lock", "a+b")
    try:
        handle.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        handle.close()
        secondary = True
        return None
    secondary = False
    return handle
