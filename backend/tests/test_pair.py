import re

import pytest

from app import pair
from app.config import settings


class _Req:
    def __init__(self, headers=None, query=None):
        self.headers = {"host": "demo.example.com", **(headers or {})}
        self.query_params = query or {}

        class _U:
            scheme = "https"
        self.url = _U()


def test_public_home_never_carries_the_token(monkeypatch):
    monkeypatch.setattr(settings, "app_token", "s3cret-token-value")
    anon = _Req()
    assert "?" not in pair.pair_url(anon)                         # the QR on a public page has no key in it
    assert "s3cret" not in pair.home_html(anon) and "s3cret" not in pair.pair_html(anon, "")
    assert "enter your access code" in pair.pair_html(anon, "")     # the pair page asks for the code instead


def test_the_owners_qr_carries_a_short_code_and_never_the_token(monkeypatch):
    monkeypatch.setattr(settings, "app_token", "s3cret-token-value")
    owner = _Req(query={"token": "s3cret-token-value"})
    url = pair.pair_url(owner)
    assert "?c=" in url and "s3cret" not in url and pair.pair_url(owner) != url
    assert pair.authed(_Req(headers={"x-equal-token": "s3cret-token-value"}))
    assert not pair.authed(_Req(query={"token": "wrong"}))


def test_no_token_configured_keeps_the_open_behaviour(monkeypatch):
    monkeypatch.setattr(settings, "app_token", "")
    assert pair.pair_url(_Req()).endswith("/pair") and pair.authed(_Req())


def test_relay_sends_pc_links_to_slipstream_on_a_server_without_a_desktop(monkeypatch):
    monkeypatch.setattr("app.windows_layout.existing_window", lambda *a, **k: 0)   # not whatever is on this screen
    from app import slipstream
    monkeypatch.setattr(slipstream, "available", lambda: False)             # a hosted server
    monkeypatch.setattr(slipstream, "running", lambda: True)                # and Slipstream bar is checking in
    slipstream.take_commands()
    assert slipstream.open_url("https://www.youtube.com") is True
    assert slipstream.take_commands() == [{"cmd": "open_url", "url": "https://www.youtube.com"}]
    assert slipstream.take_commands() == []                                  # delivered once


def test_without_slipstream_a_hosted_server_does_not_pretend(monkeypatch):
    from app import default_browser, slipstream
    monkeypatch.setattr(slipstream, "available", lambda: False)
    monkeypatch.setattr(slipstream, "running", lambda: False)

    def no_browser(url):
        raise default_browser.BrowserError("No browser could be opened.")
    monkeypatch.setattr(default_browser, "open_url", no_browser)
    assert slipstream.open_url("https://example.com") is False and slipstream.take_commands() == []
