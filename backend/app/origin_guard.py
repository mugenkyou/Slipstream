"""Stop other web pages from driving this server (and from pressing Yes on an approval card).

An open local server (no APP_TOKEN) is reachable from any tab in any browser on this PC, so a request that carries a
foreign `Origin` is refused, on HTTP and WebSocket alike. Against DNS rebinding, an open server also only answers to
local names: localhost, an IP address, a name without a dot, .local/.lan, or PUBLIC_BASE_URL's host.
Apps that are not browsers (Android service, voice agent, curl) send no Origin and are unaffected."""
from __future__ import annotations

import hmac
import ipaddress
import logging
import re
from urllib.parse import urlsplit

from .config import settings

_TOKEN = re.compile(r"([?&](?:token|t|c)=)[^&\s\"']+")
_LOOPBACK = {"localhost", "127.0.0.1", "::1"}
# The Android floating head loads its page under this name. It is Google's reserved WebView domain: no website has it.
_ANDROID_ASSETS = "https://appassets.androidplatform.net"


def owner_ok(given: str | None) -> bool:
    """The main access token itself. Compared in constant time, so it cannot be guessed from how long a refusal takes."""
    return hmac.compare_digest((given or "").encode(), settings.app_token.encode())


def token_ok(given: str | None) -> bool:
    """The main access token, or the own token of a paired device that was not disconnected."""
    if owner_ok(given):
        return True
    from . import pairing
    return bool(pairing.device_of(given))


class HideToken(logging.Filter):
    """Keep ?token=... out of the request log (WebSockets and downloads have to carry it in the address)."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.args, tuple):
            record.args = tuple(_TOKEN.sub(r"\1***", a) if isinstance(a, str) else a for a in record.args)
        record.msg = _TOKEN.sub(r"\1***", record.msg) if isinstance(record.msg, str) else record.msg
        return True


def _name(netloc: str) -> str:
    return (urlsplit("//" + netloc).hostname or "").lower()


def _local(name: str) -> bool:
    try:
        ipaddress.ip_address(name)
        return True
    except ValueError:
        return "." not in name or name.endswith((".local", ".lan"))


def allowed(origin: str | None, host: str) -> bool:
    public = urlsplit(settings.public_base_url or "").netloc.lower()
    host = host.lower()
    if not settings.app_token and not (_local(_name(host)) or _name(host) == _name(public)):
        return False
    if origin is None or origin == _ANDROID_ASSETS:
        return True
    netloc = urlsplit(origin).netloc.lower()
    return bool(netloc) and (netloc == host or netloc == public or (_name(netloc) in _LOOPBACK and _name(host) in _LOOPBACK))


class OriginGuard:
    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] in ("http", "websocket"):
            headers = {k.decode("latin-1"): v.decode("latin-1") for k, v in scope.get("headers", [])}
            if not allowed(headers.get("origin"), headers.get("host", "")):
                if scope["type"] == "websocket":
                    await send({"type": "websocket.close", "code": 1008})
                else:
                    await send({"type": "http.response.start", "status": 403, "headers": [(b"content-type", b"text/plain")]})
                    await send({"type": "http.response.body", "body": b"Refused: this request came from another website."})
                return
        await self.app(scope, receive, send)
