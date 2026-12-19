"""Human-in-the-loop gate (PRD 13.4). Enforced in code, outside the model: a worker that needs approval
awaits a future that only the user's decision (from the phone) resolves."""

from __future__ import annotations

import asyncio
from typing import Any

from . import db
from .config import settings
from .events import bus

_waiters: dict[str, asyncio.Future] = {}


class ApprovalRejected(Exception):
    pass


async def request(*, task_id: str, agent_id: str | None, kind: str, action_type: str, risk: str, title: str,
                  target: str = "", payload: dict | None = None, options: list[dict] | None = None,
                  timeout: float | None = None) -> dict:
    row = {"id": db.new_id("apr"), "task_id": task_id, "agent_id": agent_id, "kind": kind,
           "action_type": action_type, "risk": risk, "title": title, "target": target,
           "payload": payload or {}, "options": options or [], "status": "pending", "decision": None,
           "created_at": db.now(), "decided_at": None}
    db.insert("approvals", row)
    fut: asyncio.Future = asyncio.get_running_loop().create_future()
    _waiters[row["id"]] = fut
    from . import brands                                    # the card shows whose approval it is: a logo and a color
    brand = brands.approval_brand(action_type, title)
    look = brands.style(brand) if brand else {"color": None, "logo": None}
    bus.publish("approval.requested", {**row, "brand": brand, **look}, task_id=task_id, agent_id=agent_id)
    try:
        decision = await asyncio.wait_for(fut, timeout or settings.approval_timeout_s)
    except asyncio.TimeoutError:
        db.update("approvals", "id", row["id"], {"status": "expired", "decided_at": db.now()})
        bus.publish("approval.expired", {"id": row["id"]}, task_id=task_id, agent_id=agent_id)
        raise ApprovalRejected("Approval timed out — nothing was done.")
    except asyncio.CancelledError:
        db.update("approvals", "id", row["id"], {"status": "cancelled", "decided_at": db.now()})
        raise
    finally:
        _waiters.pop(row["id"], None)
    return decision


def _on_its_loop(fut: asyncio.Future, fn) -> None:
    """Decisions arrive on web worker threads; only call_soon_threadsafe wakes an idle event loop."""
    loop = fut.get_loop()
    if not loop.is_closed():
        loop.call_soon_threadsafe(fn)


def decide(approval_id: str, approved: bool, choice: str | None = None, payload: dict | None = None,
           note: str | None = None) -> dict:
    row = db.get("approvals", "id", approval_id)
    if not row:
        raise KeyError(approval_id)
    if row["status"] != "pending":
        raise ValueError(f"approval already {row['status']}")
    decision: dict[str, Any] = {"approved": approved, "choice": choice, "payload": payload, "note": note}
    db.update("approvals", "id", approval_id, {"status": "approved" if approved else "rejected",
                                                "decision": decision, "decided_at": db.now()})
    bus.publish("approval.decided", {"id": approval_id, **decision}, task_id=row["task_id"],
                agent_id=row["agent_id"], actor="user")
    fut = _waiters.get(approval_id)
    if fut and not fut.done():
        _on_its_loop(fut, lambda: fut.done() or fut.set_result(decision))
    elif not fut:
        # The worker is gone (e.g. backend restarted); record the decision but nothing will act on it.
        bus.publish("approval.orphaned", {"id": approval_id}, task_id=row["task_id"])
    return db.get("approvals", "id", approval_id)  # type: ignore[return-value]


def cancel_for_task(task_id: str) -> None:
    for row in db.query("SELECT id FROM approvals WHERE task_id = ? AND status = 'pending'", [task_id]):
        fut = _waiters.get(row["id"])
        if fut and not fut.done():
            _on_its_loop(fut, fut.cancel)
        db.update("approvals", "id", row["id"], {"status": "cancelled", "decided_at": db.now()})
