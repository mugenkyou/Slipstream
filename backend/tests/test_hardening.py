"""Outbound fetches stay on the public internet, and the access token stays out of the logs."""
import asyncio
import logging
import socket

import httpcore
import httpx
import pytest

from app import brands, origin_guard, safehttp, slipstream, webintel
from app.agents import research_agent
from app.config import settings


def _resolve(host, *_, **__):
    address = "93.184.216.34" if host == "public.example" else "127.0.0.1" if host in ("localhost", "127.0.0.1") else "100.64.0.9"
    return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, 0))]


def _redirect(to):
    return f"HTTP/1.1 302 Found\r\nLocation: {to}\r\nContent-Length: 0\r\n\r\n".encode()


class _Net(httpcore.AsyncNetworkBackend):
    """Answers from a table keyed by the Host header; records where each socket was really sent and the TLS name."""

    def __init__(self, pages):
        self.pages, self.dialled, self.names = pages, [], []

    async def connect_tcp(self, host, port, **kw):
        self.dialled.append((host, port))
        return _Stream(self)


class _Stream(httpcore.AsyncNetworkStream):
    def __init__(self, net):
        self.net, self.reply = net, b""

    async def write(self, buffer, timeout=None):
        if b"Host: " in buffer:
            host = buffer.split(b"Host: ")[1].split(b"\r\n")[0].decode()
            self.reply = self.net.pages[host]

    async def read(self, max_bytes, timeout=None):
        out, self.reply = self.reply[:max_bytes], self.reply[max_bytes:]
        return out

    async def start_tls(self, ssl_context, server_hostname=None, timeout=None):
        self.net.names.append(server_hostname)
        assert ssl_context.check_hostname and ssl_context.verify_mode
        return self

    async def aclose(self):
        pass

    def get_extra_info(self, info):
        return None


OK = b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nok"


def _dns(monkeypatch, *answers):
    """Each lookup takes the next answer (the last one repeats): a rebinding name server."""
    seen = []

    def lookup(host, *a, **k):
        ips = answers[min(len(seen), len(answers) - 1)]
        seen.append(host)
        return [(socket.AF_INET6 if ":" in ip else socket.AF_INET, 1, 6, "", (ip, 0)) for ip in ips]

    monkeypatch.setattr(safehttp.socket, "getaddrinfo", lookup)
    return seen


def _fetch(net, url, times=1):
    async def go():
        async with safehttp.client(backend=net) as c:
            return [await safehttp.get(c, url) for _ in range(times)]

    return asyncio.run(go())


@pytest.mark.parametrize("ip", ["93.184.216.34", "2606:4700:4700::1111", "::ffff:93.184.216.34"])
def test_public_addresses_are_reached_at_exactly_the_validated_address(monkeypatch, ip):
    seen, net = _dns(monkeypatch, [ip]), _Net({"site.example": OK})
    assert _fetch(net, "https://site.example/")[0].text == "ok"
    assert net.dialled == [(ip, 443)] and net.names == ["site.example"] and len(seen) == 1


@pytest.mark.parametrize("ip", ["127.0.0.1", "10.1.2.3", "192.168.0.5", "169.254.169.254", "0.0.0.0", "100.64.0.1", "224.0.0.1",
                                "240.0.0.1", "::1", "::", "fe80::1", "fd00::1", "ff02::1", "::ffff:127.0.0.1",
                                "::ffff:192.168.0.1", "2002:7f00:1::", "64:ff9b::a00:1"])
def test_private_addresses_are_never_dialled(monkeypatch, ip):
    _dns(monkeypatch, [ip])
    net = _Net({})
    with pytest.raises(ValueError):
        _fetch(net, "http://site.example/")
    assert net.dialled == []


def test_one_private_answer_among_public_ones_refuses_the_name(monkeypatch):
    _dns(monkeypatch, ["93.184.216.34", "127.0.0.1"])
    net = _Net({})
    with pytest.raises(ValueError):
        _fetch(net, "http://site.example/")
    assert net.dialled == []


def test_a_name_that_rebinds_after_the_check_cannot_move_the_connection(monkeypatch):
    _dns(monkeypatch, ["93.184.216.34"], ["127.0.0.1"])
    net = _Net({"site.example": OK})
    webintel.safe_url("http://site.example/")              # the early check sees the public answer
    with pytest.raises(ValueError):                        # the connection looks again and gets the private one
        _fetch(net, "http://site.example/")
    assert net.dialled == []


def test_a_pooled_connection_is_reused_without_a_new_lookup(monkeypatch):
    seen, net = _dns(monkeypatch, ["93.184.216.34"], ["127.0.0.1"]), _Net({"site.example": OK})

    assert [r.text for r in _fetch(net, "http://site.example/", times=2)] == ["ok", "ok"]
    assert net.dialled == [("93.184.216.34", 80)] and len(seen) == 1


def test_redirects_are_followed_checked_and_limited(monkeypatch):
    _dns(monkeypatch, ["93.184.216.34"])
    net = _Net({"a.example": _redirect("http://b.example/"), "b.example": _redirect("http://c.example/"), "c.example": OK})
    assert _fetch(net, "http://a.example/")[0].text == "ok" and len(net.dialled) == 3
    with pytest.raises(httpx.TooManyRedirects):
        _fetch(_Net({"a.example": _redirect("http://a.example/")}), "http://a.example/")
    with pytest.raises(ValueError):
        _fetch(_Net({"a.example": _redirect("file:///c:/secret")}), "http://a.example/")


def test_a_real_local_server_is_never_reached(monkeypatch):
    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    server.listen()
    server.settimeout(0.3)
    port = server.getsockname()[1]
    _dns(monkeypatch, ["93.184.216.34"], ["127.0.0.1"])
    webintel.safe_url(f"http://site.example:{port}/")
    for url in (f"http://site.example:{port}/", f"http://127.0.0.1:{port}/", f"http://[::ffff:127.0.0.1]:{port}/"):
        with pytest.raises(ValueError):
            _fetch(None, url)
    with pytest.raises(TimeoutError):
        server.accept()
    server.close()


def test_a_huge_page_is_cut_off(monkeypatch):
    _dns(monkeypatch, ["93.184.216.34"])
    net = _Net({"site.example": b"HTTP/1.1 200 OK\r\nContent-Length: 5000\r\n\r\n" + b"x" * 5000})

    async def go():
        async with safehttp.client(backend=net) as c:
            return await safehttp.get(c, "http://site.example/", limit=100)

    assert len(asyncio.run(go()).content) == 100


def test_a_redirect_from_a_public_page_into_this_pc_is_refused(monkeypatch):
    monkeypatch.setattr(safehttp.socket, "getaddrinfo", _resolve)
    async def go():
        async with safehttp.client(backend=_Net({"public.example": _redirect("http://127.0.0.1:8080/api/v1/knowledge/export.md")})) as c:
            await c.get("http://public.example/page")

    with pytest.raises(ValueError):
        asyncio.run(go())


def test_carrier_nat_addresses_count_as_inside(monkeypatch):
    monkeypatch.setattr(safehttp.socket, "getaddrinfo", _resolve)
    with pytest.raises(ValueError):
        webintel.safe_url("http://router.example/")


def test_the_token_is_masked_in_request_logs(monkeypatch):
    record = logging.LogRecord("uvicorn.access", logging.INFO, "", 0, '%s - "%s %s"', ("1.2.3.4", "GET", "/api/v1/stream?token=s3cret&x=1"), None)
    origin_guard.HideToken().filter(record)
    assert "s3cret" not in record.getMessage() and "token=***&x=1" in record.getMessage()
    monkeypatch.setattr(settings, "app_token", "right-one")
    assert origin_guard.token_ok("right-one") and not origin_guard.token_ok("wrong") and not origin_guard.token_ok(None)


def test_a_step_names_the_site_it_was_given(monkeypatch):
    monkeypatch.setitem(brands.TOOLS, "demo", ("Searching {site}", None))
    assert brands.step_info("demo", {"site": "Zomato"})["label"] == "Searching Zomato"
    assert brands.step_info("demo", {"url": "https://example.org/a"})["label"].startswith("Searching example")


@pytest.mark.parametrize("target", [r"C:\Windows\System32\calc.exe", "file:///C:/x.bat", "--gpu-launcher=cmd", "calc", "ms-settings:"])
def test_only_web_links_are_opened_on_the_pc(monkeypatch, target):
    import webbrowser
    opened = []
    monkeypatch.setattr(webbrowser, "open", lambda u, *a, **k: opened.append(u))
    monkeypatch.setattr(slipstream, "relay_ready", lambda: False)
    assert slipstream.open_url(target) is False and opened == []


def test_research_will_not_fetch_a_private_address(monkeypatch):
    monkeypatch.setattr(safehttp.socket, "getaddrinfo", _resolve)

    async def go():
        async with httpx.AsyncClient() as c:
            await research_agent.fetch_text(c, "http://127.0.0.1:8080/health")

    with pytest.raises(ValueError):            # the agent's read() turns any error into an empty page
        asyncio.run(go())


def test_the_browser_agent_only_goes_to_web_addresses():
    from app.agents.browser_agent import web_address
    assert web_address("https://example.com") and web_address(" HTTP://x.org")
    assert not any(web_address(u) for u in ("file:///c:/users", "chrome://settings", "javascript:alert(1)", "data:text/html,x", "C:\\a.txt"))
