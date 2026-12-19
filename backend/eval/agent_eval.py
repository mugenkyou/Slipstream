"""Decision eval for the agent: does the model pick the right tool, and the SAME tool every time?

First step only, tools are never executed (no side effects). Each utterance runs K times; we report
  accuracy     every tool called is in the allowed set, and at least one expected tool was called
  consistency  all K runs chose the same set of tools (non-determinism is a bug in a personal agent)
  side-effect  a side-effect tool was called where only reads were expected (the dangerous error)

Run:  python -m eval.agent_eval            (uses the configured OpenAI-compatible model; ~K*N small calls)
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
os.environ.setdefault("DATA_DIR", tempfile.mkdtemp(prefix="slipstream_agenteval_"))
os.environ.setdefault("EMBEDDINGS", "0")
try:
    from dotenv import load_dotenv
    load_dotenv(HERE.parent.parent / ".env")
except ImportError:
    pass

from app import agent, context, db  # noqa: E402

K = int(os.getenv("EVAL_RUNS", "3"))
# (utterance, allowed tools for the first step, at least one of which must appear; empty = no tool expected)
CASES = [
    ("What do you know about me?", {"about_me", "ask_memory"}),
    ("when is my gym session", {"ask_memory", "my_calendar", "whats_due"}),
    ("what's the weather in Hyderabad tomorrow", {"search_web"}),
    ("play despacito on youtube on my phone", {"open_on_phone"}),
    ("do this on my laptop tonight: prepare the weekly report", {"do_on_device"}),
    ("what's pending", {"pending_tasks"}),
    ("do all my pending tasks", {"do_pending_tasks"}),
    ("email Priya that the review moved to Friday", {"message_someone"}),
    ("what's on my calendar this week", {"my_calendar"}),
    ("summarize my unread email", {"read_inbox"}),
    ("research the latest on UPI limits and make a short deck for the team", {"run_task"}),
    ("remember that my locker code is 4471", {"remember"}),
    ("naa rent entha?", {"ask_memory"}),
    ("mera bijli bill kab due hai", {"ask_memory", "whats_due"}),
    ("what did I just say", {"session_recap"}),
    ("hi", set()),
]


async def first_step(text: str, specs: dict, tools: list[dict]) -> frozenset[str]:
    p = agent._provider()
    layers = context.build({"id": "", "instruction": text, "origin_device": "desktop", "session_id": None}, publish=False) \
        if False else {}
    system = agent.SYSTEM
    resp = await agent._chat(p, [{"role": "system", "content": system}, {"role": "user", "content": text}], tools)
    return frozenset(c.function.name for c in (resp.choices[0].message.tool_calls or []))


async def main() -> dict:
    db.conn()
    specs = await agent.tool_specs()
    tools = agent.openai_tools(specs)
    rows, acc, cons, danger = [], 0, 0, 0
    for text, allowed in CASES:
        runs = await asyncio.gather(*[first_step(text, specs, tools) for _ in range(K)])
        ok_each = [(not allowed and not r) or (bool(r) and r <= allowed) for r in runs]
        same = len(set(runs)) == 1
        side = [t for r in runs for t in r if t not in allowed and not specs[t]["readonly"]]
        rows.append({"text": text, "allowed": sorted(allowed), "chose": [sorted(r) for r in runs],
                     "accurate": all(ok_each), "consistent": same, "unexpected_side_effect": bool(side)})
        acc += all(ok_each); cons += same; danger += bool(side)
    n = len(CASES)
    summary = {"cases": n, "runs_each": K, "accuracy": round(acc / n, 3), "consistency": round(cons / n, 3),
               "unexpected_side_effects": danger, "model": agent._provider()._smart}
    (HERE / "results").mkdir(exist_ok=True)
    (HERE / "results" / "agent_eval.json").write_text(json.dumps({"summary": summary, "rows": rows}, indent=1), encoding="utf-8")
    return {"summary": summary, "rows": rows}


if __name__ == "__main__":
    out = asyncio.run(main())
    print(json.dumps(out["summary"]))
    for r in out["rows"]:
        flag = "ok " if r["accurate"] and r["consistent"] else "BAD"
        print(f"{flag} {r['text'][:52]:52} allowed={r['allowed']} chose={r['chose']}")
