"""Real (not mocked) check of the local model provider. Needs a running Ollama with a pulled model:

    OLLAMA_MODEL=qwen3.5:0.8b python -m eval.ollama_smoke

Uses a throwaway database. The first provider in the chain points at a closed port, so fallback is exercised too."""
from __future__ import annotations

import asyncio
import os
import tempfile
import time

os.environ.update(DATA_DIR=tempfile.mkdtemp(prefix="slipstream_smoke_"), LLM_PROVIDERS="compat,ollama",
                  COMPAT_BASE_URL="http://127.0.0.1:9/v1", COMPAT_API_KEY="unused", COMPAT_SMART_MODEL="unreachable",
                  EMBEDDINGS="0", PC_CONTROL="0")
os.environ.setdefault("OLLAMA_MODEL", "qwen3.5:0.8b")
os.environ.pop("OPENAI_API_KEY", None)

from pydantic import BaseModel  # noqa: E402

from app import agent  # noqa: E402
from app.llm import llm  # noqa: E402
from app.llm.breaker import breaker  # noqa: E402


class Sum(BaseModel):
    total: int


async def main() -> None:
    t = time.perf_counter()
    print("text:", repr((await llm.text("Reply in one word.", "What colour is a clear sky?"))[:80]), "served by", llm.last_provider)
    print("json:", await llm.json("Add the numbers.", "30 and 44", Sum, tier="fast", reasoning="off"), "served by", llm.last_provider)

    async def echo(name, args):
        return '{"due": []}'
    agent._invoke = echo                                       # the model call is real; the tool is not run
    r = await agent.run("What reminders do I have this week? Use the whats_due tool.", device="desktop")
    print("agent loop:", [u["name"] for u in r["tools"]], "->", r["reply"][:120])
    print("health:", [(h["name"], h["available"], h["active"], h["fallback"]) for h in llm.health()])
    print("compat open for", round(breaker.retry_in("compat")), "s; total", round(time.perf_counter() - t), "s")


asyncio.run(main())
