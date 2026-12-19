"""The phone protocol's edges: late or repeated replies, a phone that went quiet, and re-sent context."""
import asyncio

import pytest

from app import context_ingest, db, devices, phone


@pytest.fixture
def online(monkeypatch):
    monkeypatch.setattr(devices, "pc_only", lambda: False)
    monkeypatch.setattr(phone, "_device", {"online": True, "last_seen": db.now(), "info": {}})
    sent = []
    monkeypatch.setattr(phone.bus, "publish", lambda event, payload, **_: sent.append(payload))
    return sent


def test_a_reply_nobody_waits_for_is_rejected(online):
    """Also what a reply from before a backend restart looks like: waiting commands live only in memory."""
    assert phone.result("cmd_from_another_life", {"ok": True, "data": {}}) is False


def test_a_repeated_reply_is_accepted_once(online):
    async def go():
        job = asyncio.create_task(phone.command("snapshot", timeout=2))
        await asyncio.sleep(0)
        cmd = online[0]["cmd_id"]
        first = phone.result(cmd, {"ok": True, "data": {"n": 1}})
        second = phone.result(cmd, {"ok": True, "data": {"n": 2}})
        return first, second, await job

    assert asyncio.run(go()) == (True, False, {"n": 1})


def test_a_phone_that_went_quiet_gets_no_command(online, monkeypatch):
    monkeypatch.setitem(phone._device, "last_seen", db.now() - phone.ONLINE_WINDOW_S - 1)
    with pytest.raises(phone.PhoneUnavailable, match="isn't connected"):
        asyncio.run(phone.command("open_app", {"app": "maps"}))
    assert online == []                                       # nothing was sent for it to run later


def test_a_notification_synced_twice_is_stored_once():
    item = [{"package": "com.example.shop", "title": "Parcel", "text": "Arriving Tuesday", "time": 1_800_000_000_000}]
    assert context_ingest.ingest_notifications(item) == 1
    assert context_ingest.ingest_notifications(item) == 0
