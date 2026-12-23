"""Pairing a device end to end: scan, confirm, a token of its own, disconnect."""
import re
import time

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app import clients, main, pairing
from app.config import settings

MAIN = "the-main-token"


@pytest.fixture
def pc(monkeypatch):
    monkeypatch.setattr(settings, "app_token", MAIN)
    monkeypatch.setattr(pairing, "_codes", {})
    monkeypatch.setattr(clients, "_last_write", {})
    return TestClient(main.app, base_url="http://192.168.1.5:8080", headers={"X-Equal-Token": MAIN, "X-Equal-Client": "owner"})


@pytest.fixture
def phone():
    return TestClient(main.app, base_url="http://192.168.1.5:8080", headers={"X-Equal-Client": "phone1", "User-Agent": "X (Linux; Android 15; SM-S911B; wv) Chrome/130"})


def scan(pc):
    """The code inside the QR the owner sees."""
    from app import pair
    seen = []
    real, pair.qr_svg = pair.qr_svg, lambda text: seen.append(text) or real(text)
    try:
        assert pc.get("/api/v1/pair/qr.svg").status_code == 200
    finally:
        pair.qr_svg = real
    assert MAIN not in seen[0]
    return re.search(r"\?c=([\w-]+)$", seen[0])[1]


def connect(pc, phone):
    r = phone.post("/pair/redeem", json={"code": scan(pc)})
    assert r.status_code == 200
    phone.headers["X-Equal-Token"] = r.json()["token"]
    return r.json()["token"]


def test_a_scan_connects_once_and_with_its_own_token(pc, phone):
    code = scan(pc)
    for _ in range(3):                                                 # looking, as a link preview does, uses nothing up
        page = phone.get(f"/pair?c={code}").text
        assert "Connect this device?" in page and MAIN not in page
    token = phone.post("/pair/redeem", json={"code": code}).json()["token"]
    assert token != MAIN and phone.get("/api/v1/profile", headers={"X-Equal-Token": token}).status_code == 200
    assert phone.post("/pair/redeem", json={"code": code}).status_code == 410
    assert "Scan a new code" in phone.get(f"/pair?c={code}").text


def test_an_old_code_and_an_invented_one_do_nothing(pc, phone, monkeypatch):
    code, now = scan(pc), time.monotonic()
    monkeypatch.setattr(pairing.time, "monotonic", lambda: now + pairing.CODE_TTL_S + 1)
    assert phone.post("/pair/redeem", json={"code": code}).status_code == 410
    assert phone.post("/pair/redeem", json={"code": ""}).status_code == 410
    assert phone.get("/api/v1/profile", headers={"X-Equal-Token": "d_invented"}).status_code == 401


def test_the_token_is_stored_only_as_a_hash_and_survives_a_restart(pc, phone, monkeypatch):
    from app import db
    token = connect(pc, phone)
    assert token not in str(db.query("SELECT * FROM paired_devices"))
    monkeypatch.setattr(pairing, "_devices", None)                      # as after a restart
    assert phone.get("/api/v1/profile").status_code == 200


def test_disconnecting_ends_that_device_only_and_at_once(pc, phone):
    token = connect(pc, phone)
    other = TestClient(main.app, base_url="http://192.168.1.5:8080", headers={"X-Equal-Client": "phone2"})
    connect(pc, other)
    assert phone.get("/api/v1/profile").status_code == other.get("/api/v1/profile").status_code == 200
    rows = {r["id"]: r for r in pc.get("/api/v1/clients").json()["clients"]}
    assert (rows["c_phone1"]["access"], rows["c_owner"]["access"]) == ("own", "main")
    with phone.websocket_connect(f"/api/v1/stream?token={token}") as live:
        after = pc.post("/api/v1/clients/c_phone1/disconnect").json()["clients"]
        with pytest.raises(WebSocketDisconnect):                       # the open connection ends too
            live.receive_json()
    assert next(r for r in after if r["id"] == "c_phone1")["access"] == "ended"
    assert phone.get("/api/v1/profile").status_code == 401 and other.get("/api/v1/profile").status_code == 200
    connect(pc, phone)                                                 # and it may come back with a new code
    assert phone.get("/api/v1/profile").status_code == 200


def test_a_paired_device_can_neither_let_others_in_nor_throw_them_out(pc, phone):
    connect(pc, phone)
    from app import pair
    assert "?c=" not in pair.pair_url(type("R", (), {"headers": dict(phone.headers), "query_params": {}, "url": type("U", (), {"scheme": "http"})()})())
    assert MAIN not in phone.get("/").text
    pc.get("/api/v1/profile")
    assert phone.post("/api/v1/clients/c_owner/disconnect").status_code == 403
    assert pc.post("/api/v1/clients/c_owner/disconnect").status_code == 409        # the main code is changed, not disconnected


def test_a_phone_that_held_the_main_token_before_keeps_working(pc, phone):
    assert phone.get("/api/v1/profile", headers={"X-Equal-Token": MAIN}).status_code == 200
    page = phone.get(f"/pair?t={MAIN}").text
    assert "Connect this device?" in page and MAIN not in page


def test_codes_and_tokens_stay_out_of_the_request_log():
    import logging
    from app.origin_guard import HideToken
    r = logging.LogRecord("x", 20, "", 0, "%s", ("/pair?c=abc /pair?t=def /app2/?v=1&token=ghi",), None)
    HideToken().filter(r)
    assert not re.search("abc|def|ghi", r.getMessage())


def test_disconnecting_also_ends_the_tokens_it_had_before_pairing_again(pc, phone):
    first = connect(pc, phone)
    assert phone.get("/api/v1/profile").status_code == 200
    second = connect(pc, phone)
    assert phone.get("/api/v1/profile").status_code == 200
    assert pc.post("/api/v1/clients/c_phone1/disconnect").status_code == 200
    assert [phone.get("/api/v1/profile", headers={"X-Equal-Token": t}).status_code for t in (first, second)] == [401, 401]


def test_the_whole_way_in_a_real_browser(pc, monkeypatch):
    """The page behind the QR, its buttons, the app it opens, and Disconnect. The code is the one inside the QR."""
    import socket
    import threading

    import uvicorn
    from test_web_ui import ROOT
    if not (ROOT / "web" / "dist" / "index.html").exists():
        pytest.skip("web/dist is not built")
    api = pytest.importorskip("playwright.sync_api")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(main.app, port=port, lifespan="off", log_level="error"))
    threading.Thread(target=server.run, daemon=True).start()
    base = f"http://127.0.0.1:{port}"
    try:
        with api.sync_playwright() as p:
            try:
                browser = p.chromium.launch()
            except Exception as e:  # noqa: BLE001
                pytest.skip(f"no Chromium: {e}")
            page = browser.new_page(viewport={"width": 390, "height": 844})
            opened = []
            page.on("request", lambda r: opened.append(r.url) if r.url.startswith("slipstream:") else None)
            page.goto(f"{base}/pair?c={scan(pc)}")
            page.get_by_role("heading", name="Connect this device?").wait_for()
            page.get_by_role("button", name="Connect and open Slipstream").click()
            page.wait_for_url("**/app2/**")
            page.get_by_role("navigation").first.wait_for()
            token = page.evaluate("localStorage.getItem('slipstream.token')")
            assert token.startswith("d_") and token != MAIN
            page.wait_for_timeout(500)
            mine = "c_" + page.evaluate("localStorage.getItem('slipstream.client')")
            assert next(r for r in pc.get("/api/v1/clients").json()["clients"] if r["id"] == mine)["access"] == "own"
            assert pc.post(f"/api/v1/clients/{mine}/disconnect").status_code == 200
            page.goto(f"{base}/app2/")
            page.reload()
            page.get_by_role("heading", name="Sign in to Slipstream").wait_for()
            # the Android button hands the app a token of its own too
            page.goto(f"{base}/pair?c={scan(pc)}")
            link = page.evaluate("""() => new Promise((done) => { const real = fetch;
                window.fetch = async (...a) => { const r = await real(...a); r.clone().json().then((j) => done(j.token)); return r; };
                document.querySelector('[data-go=app]').click(); })""")
            assert link.startswith("d_") and all(MAIN not in u for u in opened)
            browser.close()
    finally:
        server.should_exit = True
