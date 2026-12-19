"""Stop reaches work already in progress, and cancelled work queued for an offline device never runs."""
import threading
import asyncio
import time

from app import approvals, db, devices, knowledge, sessions
from app.pc import control
from app.supervisor import supervisor


def test_stop_interrupts_a_run_that_is_waiting_on_a_tool():
    after = []

    @control.task_scoped({"halted": "stopped"})
    async def agent_like():
        await asyncio.sleep(30)                  # a slow tool or model call
        after.append("ran on")

    async def go():
        job = asyncio.create_task(agent_like())
        await asyncio.sleep(0.05)
        t = time.perf_counter()
        control.stop("test")
        control.stop("twice")                    # pressing it again is harmless
        return await job, time.perf_counter() - t

    out, took = asyncio.run(go())
    assert out == {"halted": "stopped"} and took < 0.3 and not after


def test_an_outside_cancel_is_not_swallowed():
    @control.task_scoped()
    async def forever():
        await asyncio.sleep(30)

    async def go():
        job = asyncio.create_task(forever())
        await asyncio.sleep(0.02)
        job.cancel()
        try:
            await job
        except asyncio.CancelledError:
            return "cancelled"

    assert asyncio.run(go()) == "cancelled"


def test_a_cancelled_queued_task_is_gone_when_the_device_returns():
    task = devices.queue("delete the old photos", "phone", session_id=sessions.current_id(), origin_device="desktop", context="")
    assert any(t["id"] == task["id"] for t in devices.pending_for("phone"))
    assert supervisor.cancel(task["id"]) is True
    assert not any(t["id"] == task["id"] for t in devices.pending_for("phone"))
    assert not any(x.get("task_id") == task["id"] for x in knowledge.prioritized("phone"))
    assert db.get("tasks", "id", task["id"])["status"] == "CANCELLED"
    assert supervisor.cancel(task["id"]) is False                       # idempotent


def test_a_decision_from_a_web_worker_thread_wakes_the_waiting_run():
    """The decision and Stop endpoints run on worker threads; an idle loop must still wake at once."""
    async def go():
        waiting = asyncio.create_task(approvals.request(task_id="t-thread", agent_id=None, kind="confirm", action_type="send",
                                                        risk="high", title="Send?", timeout=20))
        while not (rows := db.query("SELECT id FROM approvals WHERE task_id='t-thread' AND status='pending'")):
            await asyncio.sleep(0.02)
        threading.Timer(0.3, lambda: approvals.decide(rows[0]["id"], False)).start()
        started = time.perf_counter()
        decision = await waiting
        return decision, time.perf_counter() - started

    decision, took = asyncio.run(go())
    assert decision["approved"] is False and took < 2, f"took {took:.1f} s"
