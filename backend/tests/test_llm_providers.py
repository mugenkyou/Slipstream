"""Provider chain, fallback, roles and the circuit breaker, against real HTTP servers on this machine (and dead ports)."""
import asyncio
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from app import agent
from app.llm import LLMUnavailable, Router
from app.llm.breaker import breaker
from app.llm.openai_compat import OpenAICompatible



def serve(behaviour: str):
    hits = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            hits.append(self.rfile.read(int(self.headers["content-length"])))
            if behaviour == "slow":
                threading.Event().wait(1.5)
            body = b"not json at all" if behaviour == "garbage" else json.dumps(
                {"id": "1", "object": "chat.completion", "created": 0, "model": "m", "choices": [
                    {"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": "hello"}}]}).encode()
            try:
                self.send_response(200)
                self.send_header("content-type", "application/json")
                self.send_header("content-length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            except OSError:
                pass                                   # the client gave up (the timeout case)
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{server.server_address[1]}/v1", hits


def provider(name, url, **kw):
    p = OpenAICompatible(name, "k", "smart-model", "fast-model", url, **kw)
    p._low_usage = True                                # no client retries: one request per attempt
    return p


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(breaker, "clock", lambda: now[0])
    breaker._failures.clear()
    breaker._open_until.clear()
    yield now
    breaker._failures.clear()
    breaker._open_until.clear()


def router(*providers) -> Router:
    r = Router()
    r.providers = list(providers)
    return r


DEAD = "http://127.0.0.1:9/v1"


@pytest.mark.parametrize("bad", ["refused", "slow", "garbage"])
def test_a_failing_provider_falls_back(bad):
    url = DEAD if bad == "refused" else serve(bad)[0]
    r = router(provider("compat", url, timeout=0.4), provider("ollama", serve("ok")[0]))
    assert asyncio.run(r.text("s", "u")) == "hello" and r.last_provider == "ollama"


def test_all_providers_down_says_so():
    with pytest.raises(LLMUnavailable):
        asyncio.run(router(provider("compat", DEAD, timeout=0.4)).text("s", "u"))


def test_three_failures_rest_a_provider_and_it_comes_back(fresh):
    url, hits = serve("garbage")
    r = router(provider("compat", url), provider("ollama", serve("ok")[0]))
    for _ in range(5):
        assert asyncio.run(r.text("s", "u")) == "hello"
    assert len(hits) == 3                                               # not asked again while resting
    health = {h["name"]: h for h in r.health()}
    assert not health["compat"]["available"] and health["ollama"]["active"] and health["ollama"]["fallback"]
    assert health["ollama"]["models"]["pilot"] == "smart-model" and "127.0.0.1" not in json.dumps(health)
    fresh[0] += 121
    asyncio.run(r.text("s", "u"))
    assert len(hits) == 4


def test_concurrent_requests_during_a_failure_all_get_answers():
    url, _ = serve("garbage")
    r = router(provider("compat", url), provider("ollama", serve("ok")[0]))

    async def go():
        return await asyncio.gather(*[r.text("s", "u") for _ in range(12)])
    assert asyncio.run(go()) == ["hello"] * 12 and not breaker.allow("compat")


def test_the_agent_loop_uses_the_same_fallback_and_hides_secrets_from_the_model(monkeypatch):
    url, hits = serve("ok")
    dead, good = provider("compat", DEAD, timeout=0.4), provider("ollama", url)
    monkeypatch.setattr(agent, "_chain", lambda: [dead, good])
    r = asyncio.run(agent._chat(dead, [{"role": "user", "content": "my password: hunter2"}], None))
    assert r.choices[0].message.content == "hello"
    assert b"hunter2" not in hits[0] and b"[hidden]" in hits[0]


def test_the_router_hides_secrets_from_the_model():
    url, hits = serve("ok")
    asyncio.run(router(provider("ollama", url)).text("key sk-abcdefghijklmnopqrstuvwx", "OTP code 482913"))
    assert b"sk-abcdefghij" not in hits[0] and b"482913" not in hits[0]


def test_roles_pick_the_model():
    p = OpenAICompatible("ollama", "k", "big", "small", DEAD, vision="eyes")
    assert [p.model(r) for r in ("fast", "smart", "pilot", "vision")] == ["small", "big", "big", "eyes"]
