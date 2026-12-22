"""Is Slipstream looking at the user's screen right now? True only while a picture of it is being taken or read by a model.

The code that takes or reads the picture says so itself, with `looking()`; nothing is guessed from task names. Reading a
window's buttons and text through Windows accessibility is not looking. Overlapping looks are counted, and every look ends
in a `finally`, so an error, a cancel or Stop can never leave the blue light on."""
from __future__ import annotations

import contextlib
import functools
import logging
import threading

log = logging.getLogger("slipstream.perception")
_lock = threading.Lock()         # captures run on worker threads
_looks = 0
_seq = 0                         # events from different threads may arrive out of order: the highest number is the latest


def active() -> bool:
    return _looks > 0


def state() -> dict:
    with _lock:
        return {"active": _looks > 0, "seq": _seq}


def _change(by: int) -> None:
    global _looks, _seq
    with _lock:
        before, _looks = _looks, _looks + by
        if bool(before) == bool(_looks):
            return
        _seq += 1
        now = {"active": _looks > 0, "seq": _seq}
    try:
        from .events import bus
        bus.publish("perception.changed", now, actor="perception")
    except Exception:  # the bar also polls the state, so a lost event is corrected within a second
        log.exception("could not announce a screen look")


@contextlib.contextmanager
def looking():
    """Hold this while a picture of the screen is taken or read. Also a decorator for ordinary functions."""
    _change(1)
    try:
        yield
    finally:
        _change(-1)


def looks(fn):
    """The same for a coroutine function: from the picture to the model's answer."""
    @functools.wraps(fn)
    async def run(*args, **kwargs):
        with looking():
            return await fn(*args, **kwargs)
    return run
