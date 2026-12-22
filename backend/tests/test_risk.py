"""The risk engine's matrix, exact-action approval, redaction and the audit record."""
import asyncio
import io
import json
import logging

import pytest

from app import approvals, db, mcp_tools, redact, risk, ui_prefs
from app.events import bus

SNAPSHOT = '''window "WhatsApp"
├── (10,10) edit "Type a message"  [action: type]
├── (20,20) button "Send"  [action: click]
├── (30,30) edit "Search or start new chat"  [action: type]
└── (40,40) button ""  [action: click]

window "Bank"
├── (50,50) edit "Password"  [action: type]  [password]
├── (60,60) edit "Enter OTP"  [action: type]
├── (70,70) button "Delete account"  [action: click]
├── (80,80) button "Buy now"  [action: click]
├── (90,90) button "Post"  [action: click]
├── (95,95) button "Sort order"  [action: click]
└── (99,99) edit "PIN code"  [action: type]'''


def screen() -> risk.Screen:
    s = risk.Screen()
    s.read(SNAPSHOT)
    return s


def pc(real, args, s=None):
    c = risk.classify_pc(real, args, s or screen())
    return c.risk.value, c.decision.value


def test_every_registered_tool_has_metadata_that_matches_its_readonly_hint():
    listed = asyncio.run(mcp_tools.mcp.list_tools())
    assert {t.name for t in listed} == set(risk.TOOLS)
    for t in listed:
        readonly = bool(getattr(t.annotations, "read_only_hint", False))
        assert readonly == (risk.TOOLS[t.name].risk_class is risk.Risk.READ), t.name


@pytest.mark.parametrize("real,args,expected", [
    ("Snapshot", {}, ("read", "allow")),
    ("App", {"mode": "launch", "name": "Notepad"}, ("reversible", "allow")),
    ("Click", {"loc": [20, 20]}, ("outbound", "approval_required")),          # Send
    ("Click", {"loc": [90, 90]}, ("outbound", "approval_required")),          # Post
    ("Click", {"loc": [80, 80]}, ("financial", "approval_required")),         # Buy
    ("Click", {"loc": [70, 70]}, ("destructive", "approval_required")),       # Delete
    ("Click", {"loc": [40, 40]}, ("outbound", "approval_required")),          # unnamed
    ("Click", {"loc": [500, 500]}, ("outbound", "approval_required")),        # vision-located, unknown
    ("Click", {"loc": [95, 95]}, ("reversible", "allow")),                    # "Sort order" is not an order
    ("Click", {"loc": [10, 10]}, ("reversible", "allow")),                    # focusing a box
    ("Type", {"loc": [10, 10], "text": "hi", "press_enter": True}, ("outbound", "approval_required")),
    ("Type", {"loc": [30, 30], "text": "ravi", "press_enter": True}, ("reversible", "allow")),
    ("Type", {"loc": [50, 50], "text": "hunter2"}, ("credential", "refused")),
    ("Type", {"loc": [60, 60], "text": "482913"}, ("credential", "refused")),
    ("Type", {"loc": [30, 30], "text": "sk-abcdefghijklmnopqrstuvwx"}, ("credential", "refused")),
    ("Type", {"loc": [30, 30], "text": "4111 1111 1111 1111"}, ("credential", "refused")),
    ("Type", {"loc": [99, 99], "text": "560001"}, ("reversible", "allow")),   # an Indian postal PIN code
    ("Shortcut", {"shortcut": "ctrl+c"}, ("reversible", "allow")),
    ("Shortcut", {"shortcut": "f4 + Alt"}, ("destructive", "approval_required")),
    ("Shortcut", {"shortcut": "enter"}, ("outbound", "approval_required")),   # nothing known to be focused
    ("FileSystem", {"mode": "delete", "path": "x"}, ("destructive", "approval_required")),
    ("SomethingNew", {}, ("destructive", "approval_required")),
])
def test_pc_matrix(real, args, expected):
    assert pc(real, args) == expected


def test_enter_is_judged_by_where_the_focus_is():
    s = screen()
    s.focus = s.at(loc=[10, 10])
    assert pc("Shortcut", {"shortcut": "ctrl+return"}, s) == ("outbound", "approval_required")
    s.focus = s.at(loc=[30, 30])
    assert pc("Shortcut", {"shortcut": "enter"}, s) == ("reversible", "allow")


def test_a_missing_declaration_is_never_safe():
    assert risk.classify("brand_new_tool", {}).decision is risk.Decision.APPROVE
    with pytest.raises(Exception):
        risk.ToolMeta(timeout_s=3)                       # risk_class has no default
    with pytest.raises(Exception):
        risk.ToolMeta(risk_class="read", risk="read")    # and unknown fields are rejected


# ---- approvals bind to exactly one action -------------------------------------------------------------------------
async def _card():
    for _ in range(200):
        if rows := db.query("SELECT * FROM approvals WHERE status = 'pending' ORDER BY created_at DESC"):
            return rows[0]
        await asyncio.sleep(0.01)
    raise AssertionError("no approval card")


def _delete():
    return risk.classify("unknown_delete", {"path": "a.txt"})


def test_approval_runs_exactly_what_was_shown_and_only_once():
    async def go():
        args = {"path": "a.txt"}
        job = asyncio.create_task(risk.authorize(_delete(), args, application="Explorer", target="a.txt"))
        card = await _card()
        args["path"] = "C:/Windows"                                    # changed after the card was shown
        payload = card["payload"]
        for needed in ("Action:", "Application: Explorer", "Target: a.txt", "Risk: destructive", "Why approval", "a.txt"):
            assert needed in payload["message"]
        assert payload["digest"] == risk.digest("unknown_delete", {"path": "a.txt"})
        approvals.decide(card["id"], True, payload={"path": "other"})  # an edited reply changes nothing either
        assert await job == {"path": "a.txt"}
        with pytest.raises(ValueError):
            approvals.decide(card["id"], True)                          # duplicate
    asyncio.run(go())


@pytest.mark.parametrize("how,decision", [("no", "rejected"), ("silence", "expired"), ("cancel", "cancelled")])
def test_no_silence_and_cancel_all_mean_nothing_runs(how, decision, monkeypatch):
    monkeypatch.setattr(approvals.settings, "approval_timeout_s", 0.2 if how == "silence" else 30)

    async def go():
        job = asyncio.create_task(risk.authorize(_delete(), {"path": "a.txt"}, task_id=f"task_{how}"))
        card = await _card()
        if how == "no":
            approvals.decide(card["id"], False)
        elif how == "cancel":
            approvals.cancel_for_task(f"task_{how}")
        with pytest.raises(asyncio.CancelledError if how == "cancel" else risk.Refused):
            await job
        with pytest.raises(ValueError):
            approvals.decide(card["id"], True)                      # too late: the card is closed
    asyncio.run(go())
    rows = db.query("SELECT data FROM events WHERE type = 'risk.decision' AND task_id = ?", [f"task_{how}"])
    assert [r["data"]["decision"] for r in rows] == ["approval_required", decision]


def test_approval_cannot_allow_a_credential(monkeypatch):
    async def yes(**_):
        raise AssertionError("a refused action must not even show a card")
    monkeypatch.setattr(approvals, "request", yes)
    c = risk.classify("open_site", {"site": "https://x.test/?token=abcdef123456789"})
    with pytest.raises(risk.Refused):
        asyncio.run(risk.authorize(c, {}))


def test_audit_records_allowed_and_refused_calls_without_the_secret():
    before = db.query("SELECT COUNT(*) AS n FROM events WHERE type = 'risk.decision'")[0]["n"]
    mcp_tools.remember(fact="I like filter coffee")
    out = mcp_tools.send_link_to_laptop("https://x.test/?token=SECRETTOKEN123456")
    assert json.loads(out)["status"] == "refused"
    rows = db.query("SELECT data FROM events WHERE type = 'risk.decision' ORDER BY seq")[before:]
    records = [r["data"] for r in rows]
    assert [(r["tool"], r["decision"], r["risk_class"]) for r in records] == [
        ("remember", "allow", "state_change"), ("send_link_to_laptop", "refused", "credential")]
    for r in records:
        assert set(r) == {"task_id", "device", "tool", "risk_class", "decision", "approver", "duration_ms", "result_summary"}
    assert "SECRETTOKEN123456" not in json.dumps(db.query("SELECT data FROM events"), default=str)


# ---- redaction: always check what actually comes out ----------------------------------------------------------------
@pytest.mark.parametrize("text,secret", [
    ("key sk-or-v1-abcdefghijklmnopqrstuvwx end", "abcdefghijklmnop"),
    ("Authorization: Bearer abc.def-ghi_jkl123456", "ghi_jkl"),
    ("X-Equal-Token: 9f8e7d6c5b4a3f2e1d", "9f8e7d6c"),
    ("GET /api/v1/tasks?token=abcdef1234567890 200", "abcdef1234567890"),
    ("OPENAI_API_KEY=abc123def456ghi", "abc123def456"),
    ("Your OTP is 482913, valid 10 minutes", "482913"),
    ("482913 is your OTP for HDFC", "482913"),
    ("verification code: 5521", "5521"),
    ("my password: hunter2!", "hunter2"),
    ("UPI PIN is 482913", "482913"),
    ("card 4111 1111 1111 1111 exp", "4111 1111"),
    ("-----BEGIN RSA PRIVATE KEY-----\nMIIEow\n-----END RSA PRIVATE KEY-----", "MIIEow"),
    ("नमस्ते, password: गुप्त123 है", "गुप्त123"),
    ('{"user": "ravi", "api_key": "plainvalue123"}', "plainvalue123"),
])
def test_secrets_are_hidden_and_stay_hidden(text, secret):
    once = redact.redact(text)
    assert secret not in once and redact.HIDDEN in once, once
    assert redact.redact(once) == once                              # repeating changes nothing


@pytest.mark.parametrize("text", [
    "Meeting at 10:30 on 12 March 2026", "Order 1234567812345678 shipped", "It's 24 degrees in Pune",
    "Security deposit of 25000 is due", "Login to the portal before 2026", "PIN: 560001, Bengaluru",
    "The password is required", "Reset your password from settings", "total_tokens 1200", "Call +91 98765 43210",
    "", "{not json", "[1, 2, 3]",
])
def test_ordinary_text_is_left_alone(text):
    assert redact.redact(text) == text


def test_nested_structures_and_the_original_are_untouched():
    data = {"items": [{"password": "p@ss", "note": "otp code 998877"}, "plain"], "max_tokens": 100, "pin": 4821}
    out = redact.redact(data)
    assert "p@ss" not in json.dumps(out) and "998877" not in json.dumps(out) and out["pin"] == redact.HIDDEN
    assert out["max_tokens"] == 100 and data["items"][0]["password"] == "p@ss"


def test_own_keys_are_hidden_wherever_they_appear(monkeypatch):
    monkeypatch.setenv("DEMO_API_KEY", "zzzz-my-own-value-123")
    assert "zzzz-my-own" not in redact.redact("echo zzzz-my-own-value-123")


def test_logs_and_tracebacks_do_not_leak():
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    log = logging.getLogger("slipstream.test_leak")
    log.addHandler(handler)
    try:
        log.warning("calling with %s", "Bearer abcdefghijklmnop123456")
        log.warning("GET %s %d", "/x?token=abcdef1234567890", 200)
        try:
            raise ValueError("bad key sk-abcdefghijklmnopqrstuvwx")
        except ValueError:
            log.exception("boom")
    finally:
        log.removeHandler(handler)
    out = stream.getvalue()
    for secret in ("abcdefghijklmnop123456", "abcdef1234567890", "sk-abcdefghij"):
        assert secret not in out
    assert out.count(redact.HIDDEN) >= 3


def test_traces_are_redacted_but_the_phone_still_gets_what_it_must_type():
    async def go():
        q = bus.subscribe("*")
        bus.publish("tool.call", {"input": "password: hunter2"})
        bus.publish("phone.command", {"args": {"text": "password: hunter2"}})
        a, b = await q.get(), await q.get()
        bus.unsubscribe(q)
        return a, b
    traced, command = asyncio.run(go())
    assert "hunter2" not in json.dumps(traced)
    assert command["data"]["args"]["text"] == "password: hunter2"                       # delivered intact
    stored = db.query("SELECT data FROM events WHERE type IN ('tool.call','phone.command')")
    assert "hunter2" not in json.dumps(stored, default=str)                             # stored redacted


# ---- the "ask me before sending a message" switch -----------------------------------------------------------------
@pytest.fixture
def messages_free():
    ui_prefs.save({"approve_messages": False})
    yield
    ui_prefs.save({"approve_messages": True})


def test_the_switch_frees_only_messages(messages_free):
    chat = screen()
    chat.focus = chat.elements[0]
    assert pc("Click", {"label": 1})[1] == "allow"                                   # Send in WhatsApp
    assert pc("Type", {"label": 0, "text": "hi", "press_enter": True})[1] == "allow"
    assert pc("Shortcut", {"shortcut": "enter"}, chat)[1] == "allow"
    for label in (3, 6, 7, 8):                                                       # unnamed, delete, buy, post
        assert pc("Click", {"label": label})[1] == "approval_required"
    assert pc("Type", {"label": 4, "text": "x"})[1] == "refused"                     # a password, whatever the switch says
    for label, app in (("Send", "PayPal"), ("Send", ""), ("Send money", "WhatsApp"), ("Send ₹500", "WhatsApp"),
                       ("Pay", "WhatsApp"), ("Send and delete", "Gmail"), ("Share", "WhatsApp")):
        assert risk.label_risk(label, "", app).decision is risk.Decision.APPROVE, (label, app)
    assert risk.classify("groww_place_order", {}).decision is risk.Decision.APPROVE


def test_messages_ask_until_the_switch_is_off():
    assert ui_prefs.get()["approve_messages"] is True
    assert pc("Click", {"label": 1})[1] == "approval_required"


def test_only_the_real_site_counts_as_a_messaging_app():
    assert risk.message_site("https://web.whatsapp.com/") == "whatsapp"
    for url in ("https://whatsapp.evil.com/", "https://evil.com/web.whatsapp.com", "http://web.whatsapp.com/", ""):
        assert risk.message_site(url) == ""


def test_a_web_page_cannot_name_itself_after_a_mail_app(messages_free):
    """A browser window's title is whatever the page says, so it never earns the "messages go without asking" rule."""
    for window in ("Gmail - Google Chrome", "Slack | general - Microsoft​ Edge", "WhatsApp - Mozilla Firefox"):
        assert risk.label_risk("Send", "Button", window).decision is risk.Decision.APPROVE, window
