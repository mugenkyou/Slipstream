"""How Slipstream fetches a link that a model, a web page or a search result gave it (SSRF, DNS rebinding).

The name is resolved once, inside the connection itself: every answer must be a public address, and the socket is
opened to that validated address, so a second lookup cannot swap it. httpcore still takes the TLS server name (SNI and
certificate check) and the Host header from the URL. Redirects go through the same path. A proxy would resolve the name
itself and defeat this, so environment proxies are ignored here.

Not for endpoints the owner configured (a local model server, mem0): those are allowed to be private."""
from __future__ import annotations

import asyncio
import ipaddress
import socket

import httpcore
import httpx

MAX_REDIRECTS = 5
MAX_BYTES = 2_000_000
DEADLINE_S = 30
_NAT64 = ipaddress.ip_network("64:ff9b::/96")


class Blocked(ValueError):
    pass


def public_ip(address: str) -> bool:
    ip = ipaddress.ip_address(address)
    if ip.version == 6:                                   # judge the IPv4 address hidden inside, where there is one
        inner = ip.ipv4_mapped or ip.sixtofour
        if inner is None and ip in _NAT64:
            inner = ipaddress.ip_address(int(ip) & 0xFFFFFFFF)
        ip = inner or ip
    return ip.is_global and not ip.is_multicast


def resolve(host: str) -> list[str]:
    """Every address of `host`, all public, or Blocked. One forbidden answer spoils the lot."""
    try:
        found = [str(ipaddress.ip_address(host))]
    except ValueError:
        try:
            found = [info[4][0] for info in socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)]
        except (socket.gaierror, UnicodeError) as e:
            raise Blocked("That address doesn't resolve.") from e
    if not found or not all(public_ip(a) for a in found):
        raise Blocked("That link points inside your own network, so I won't open it.")
    return list(dict.fromkeys(found))


def check_url(url: str) -> str:
    u = httpx.URL(url.strip())
    if u.scheme not in ("http", "https") or not u.host or u.userinfo:
        raise Blocked("Only normal http(s) links can be read.")
    return str(u)


class _Pinned(httpcore.AsyncNetworkBackend):
    def __init__(self, inner: httpcore.AsyncNetworkBackend) -> None:
        self.inner = inner

    async def connect_tcp(self, host, port, timeout=None, local_address=None, socket_options=None):
        addresses = await asyncio.to_thread(resolve, host)
        for i, address in enumerate(addresses):
            try:
                return await self.inner.connect_tcp(address, port, timeout=timeout, local_address=local_address,
                                                    socket_options=socket_options)
            except (httpcore.ConnectError, httpcore.ConnectTimeout):
                if i == len(addresses) - 1:
                    raise

    async def connect_unix_socket(self, path, timeout=None, socket_options=None):
        raise Blocked("Only normal http(s) links can be read.")

    async def sleep(self, seconds):
        await self.inner.sleep(seconds)


class _Transport(httpx.AsyncHTTPTransport):
    def __init__(self, backend: httpcore.AsyncNetworkBackend | None = None, **kw) -> None:
        super().__init__(trust_env=False, **kw)
        if not hasattr(self._pool, "_network_backend"):        # httpx internals moved: fail closed, never unpinned
            raise RuntimeError("safehttp cannot pin connections with this version of httpx")
        self._pool._network_backend = _Pinned(backend or httpcore.AnyIOBackend())


async def _check(request: httpx.Request) -> None:               # runs for the first request and every redirect
    check_url(str(request.url))


def client(*, timeout: float = 15, headers: dict | None = None, backend=None, verify=True) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=_Transport(backend, verify=verify), timeout=timeout, headers=headers,
                             follow_redirects=True, max_redirects=MAX_REDIRECTS, trust_env=False,
                             event_hooks={"request": [_check]})


async def get(c: httpx.AsyncClient, url: str, *, limit: int = MAX_BYTES, headers: dict | None = None) -> httpx.Response:
    """GET with a ceiling on size (the rest is dropped) and on total time."""
    async with asyncio.timeout(DEADLINE_S):
        async with c.stream("GET", url, headers=headers) as r:
            body = bytearray()
            async for chunk in r.aiter_bytes():
                body += chunk
                if len(body) >= limit:
                    break
    keep = [(k, v) for k, v in r.headers.multi_items() if k.lower() not in ("content-encoding", "content-length", "transfer-encoding")]
    return httpx.Response(r.status_code, headers=keep, content=bytes(body[:limit]), request=r.request)
