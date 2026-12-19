"""Reminder Agent: turns due dates found in personal context (bill SMS, conversations) into device reminders.
The phone executes the `device.reminder` event (calendar/alarm), so the reminder lives on the user's device."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from pydantic import BaseModel, Field

from ..llm import llm
from .base import WorkerContext, WorkerError

IST = timezone(timedelta(hours=5, minutes=30))


class Reminder(BaseModel):
    title: str = Field(description="Short reminder title in the user's language")
    when_iso: str = Field(description="ISO-8601 datetime with +05:30 offset for when to remind")
    note: str = Field(description="One line with the key facts (amount, account, who)")


class Reminders(BaseModel):
    reminders: list[Reminder]


async def run(ctx: WorkerContext) -> dict:
    now = datetime.now(IST)
    ctx.op("Working out what to remind you about and when")
    out = await llm.json(
        f"You schedule reminders. Now is {now.isoformat(timespec='minutes')} (IST). Use only facts in the context. "
        f"Default to 9:00 AM IST the day before a due date when no time is given. Titles in the user's language ({ctx.language}).",
        f"User request: {ctx.task['instruction']}\nThis step: {ctx.instruction}\n\nContext:\n{ctx.dep_digest(4000)}",
        Reminders, tier="fast", max_tokens=1200)
    valid = []
    for r in out.reminders[:5]:
        try:
            when = datetime.fromisoformat(r.when_iso)
            if when.tzinfo is None:
                when = when.replace(tzinfo=IST)
        except ValueError:
            continue
        if when < now:
            when = now + timedelta(minutes=5)
        item = {"title": r.title, "when": when.isoformat(timespec="minutes"), "epoch_ms": int(when.timestamp() * 1000),
                "note": r.note}
        valid.append(item)
        ctx.emit("device.reminder", **item)
        ctx.tool("device.schedule_reminder", r.title, item["when"])
    if not valid:
        raise WorkerError("Found nothing concrete to remind you about.")
    return {"summary": "Scheduled " + "; ".join(f"{v['title']} ({v['when'][:16].replace('T', ' ')})" for v in valid),
            "reminders": valid}
