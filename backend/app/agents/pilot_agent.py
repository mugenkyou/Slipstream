"""The PC role agent: drives a Windows app through the Pilot loop."""
from __future__ import annotations

from ..pc import pilot, windows
from .base import WorkerContext, WorkerError


async def run(ctx: WorkerContext) -> dict:
    if not windows.available():
        raise WorkerError("PC control needs Windows with the uiautomation package.")
    ctx.op("Driving the app on your PC")
    out = await pilot.run(ctx.instruction, ctx.task_id, on_step=lambda s: ctx.op(s))
    ctx.tool("pc.pilot", ctx.instruction[:200], f"{out['status']}: {out['summary']}"[:300],
             status={"done": "ok", "unverified": "unconfirmed"}.get(out["status"], "error"))
    if out["status"] not in ("done", "unverified"):              # unverified is not a failure: its summary says to check
        raise WorkerError(f"{out['summary']} Last step: {out['last_action'] or 'none'}.")
    return out
