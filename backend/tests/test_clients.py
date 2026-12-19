from app import clients


class _Req:
    def __init__(self, headers, ip="1.2.3.4"):
        self.headers = headers
        self.client = type("C", (), {"host": ip})()


def test_each_device_is_recorded_once_and_counted(monkeypatch):
    monkeypatch.setattr(clients, "_last_write", {})
    ua = "Mozilla/5.0 (Linux; Android 14; SM-G990B2; wv) AppleWebKit/537.36 Chrome/120 Mobile Safari/537.36"
    phone = _Req({"x-equal-client": "abc123", "user-agent": ua})
    coworker = _Req({"x-equal-client": "zzz999", "user-agent": "Mozilla/5.0 (Windows NT 10.0) Chrome/120 Safari/537.36"}, ip="9.9.9.9")
    clients.touch(phone); clients.touch(coworker)
    rows = {r["id"]: r for r in clients.listing(phone)}
    assert rows["c_abc123"]["you"] and rows["c_abc123"]["label"].startswith("Android app")
    assert not rows["c_zzz999"]["you"] and rows["c_zzz999"]["ip"] == "9.9.9.9" and rows["c_zzz999"]["label"].startswith("Windows PC")


def test_no_client_id_falls_back_to_address_and_browser():
    a = _Req({"user-agent": "X"}, ip="1.1.1.1"); b = _Req({"user-agent": "X"}, ip="2.2.2.2")
    assert clients.client_id(a).startswith("f_") and clients.client_id(a) != clients.client_id(b)
