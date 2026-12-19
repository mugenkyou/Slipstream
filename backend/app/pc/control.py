"""One owner of this PC's mouse and keyboard, and the emergency stop.

Every code path that moves the pointer or presses keys holds `drive()` (threads) or `adrive()` (async) while it does,
so two of them never interleave. `stop()` bumps an epoch: whatever began before it raises `Stopped` at its next input
event. `check()` is called by the low-level senders."""
from __future__ import annotations

import asyncio
import contextlib
import contextvars
import functools
import logging
import sys
import threading
import time
from typing import Callable

log = logging.getLogger("slipstream.pc")


class Stopped(Exception):
    """The user pressed Stop: send no more input."""


_lock = threading.Lock()
_epoch = 0
_mine: contextvars.ContextVar[int | None] = contextvars.ContextVar("slipstream_input", default=None)
_on_stop: list[Callable[[], None]] = []
_began: contextvars.ContextVar[int | None] = contextvars.ContextVar("slipstream_task_began", default=None)
BUSY_TIMEOUT_S = 15.0


def epoch() -> int:
    return _epoch


def busy() -> bool:
    return _lock.locked()


def on_stop(fn: Callable[[], None]) -> None:
    if fn not in _on_stop:
        _on_stop.append(fn)


_running: set[tuple[asyncio.AbstractEventLoop, asyncio.Task]] = set()


def task_scoped(on_stop_return=None):
    """A run that Stop can interrupt: it is cancelled where it waits (model or tool call), and may not send input
    afterwards. Returns `on_stop_return` when stopped."""
    def wrap(fn):
        @functools.wraps(fn)
        async def run(*args, **kwargs):
            token = _began.set(_epoch)
            task = asyncio.current_task()
            entry = (asyncio.get_running_loop(), task)
            _running.add(entry)
            try:
                return await fn(*args, **kwargs)
            except asyncio.CancelledError:
                if not stopped() or task.cancelling() > 1:      # someone else cancelled us too: pass it on
                    raise
                task.uncancel()
                return dict(on_stop_return) if isinstance(on_stop_return, dict) else on_stop_return
            finally:
                _running.discard(entry)
                _began.reset(token)
        return run
    return wrap


def stopped() -> bool:
    """Has Stop been pressed since this run began?"""
    began = _began.get()
    return began is not None and began != _epoch


def check() -> None:
    mine = _mine.get()
    if mine is not None and mine != _epoch:
        raise Stopped("Stopped by the user.")


def _enter(since: int | None):
    start = since if since is not None else _began.get() if _began.get() is not None else _epoch
    if start != _epoch:
        _lock.release()
        raise Stopped("Stopped by the user.")
    token = _mine.set(start)
    threading.Thread(target=_watch_escape, args=(start,), daemon=True).start()
    return token


def _leave(token) -> None:
    _mine.reset(token)
    _lock.release()


@contextlib.contextmanager
def drive(since: int | None = None):
    """Hold the mouse and keyboard (blocking code). Nested use inside an owner is a no-op."""
    if _mine.get() is not None:
        check()
        yield
        return
    if not _lock.acquire(timeout=BUSY_TIMEOUT_S):
        raise Stopped("The mouse and keyboard are busy with another action.")
    token = _enter(since)
    try:
        yield
    finally:
        _leave(token)


@contextlib.asynccontextmanager
async def adrive(since: int | None = None):
    if _mine.get() is not None:
        check()
        yield
        return
    end = time.monotonic() + BUSY_TIMEOUT_S
    while not _lock.acquire(blocking=False):            # polling, so a cancelled waiter never leaves the lock taken
        if time.monotonic() > end:
            raise Stopped("The mouse and keyboard are busy with another action.")
        await asyncio.sleep(0.02)
    token = _enter(since)
    try:
        yield
    finally:
        _leave(token)


def release_keys() -> None:
    """Let go of every modifier and mouse button, in case an action was cut off while holding one."""
    if sys.platform != "win32":
        return
    import ctypes
    user32 = ctypes.WinDLL("user32")
    for vk in (0x10, 0x11, 0x12, 0x5B):                  # shift, ctrl, alt, win
        if user32.GetAsyncKeyState(vk) & 0x8000:
            user32.keybd_event(vk, 0, 0x2, 0)
    for down, up in ((0x01, 0x0004), (0x02, 0x0010)):    # left, right button
        if user32.GetAsyncKeyState(down) & 0x8000:
            user32.mouse_event(up, 0, 0, 0, 0)


def _cancel_once(task: asyncio.Task) -> None:
    if not task.done() and not task.cancelling():          # a second Stop must not look like an outside cancel
        task.cancel()


def stop(reason: str = "stop button") -> None:
    global _epoch
    _epoch += 1
    log.warning("EMERGENCY STOP (%s)", reason)
    try:
        release_keys()
    except Exception as e:  # noqa: BLE001 - stopping must not fail
        log.warning("releasing keys failed: %s", e)
    for loop, task in list(_running):
        if not loop.is_closed():
            loop.call_soon_threadsafe(_cancel_once, task)
    for fn in list(_on_stop):
        try:
            fn()
        except Exception as e:  # noqa: BLE001
            log.warning("stop handler failed: %s", e)


def _watch_escape(start: int) -> None:
    """While the assistant is driving, two presses of Esc within 0.6 s stop it."""
    if sys.platform != "win32":
        return
    import ctypes
    user32 = ctypes.WinDLL("user32")
    was, last, quiet = False, 0.0, time.monotonic() + 30
    user32.GetAsyncKeyState(0x1B)
    while _epoch == start and time.monotonic() < quiet:
        down = bool(user32.GetAsyncKeyState(0x1B) & 0x8000)
        if down and not was:
            now = time.monotonic()
            if now - last < 0.6:
                stop("Esc twice")
                return
            last = now
        was = down
        if not _lock.locked():
            return
        time.sleep(0.03)
