"""Intent-detection eval: code-mixed commands (English, Hinglish, Tenglish, Telugu/Hindi script) with the expected
intent, route and device per clause. Measures the instant rules tier (no model needed).

Run: .venv/Scripts/python eval/intent_eval.py   -> eval/results/intent_eval.json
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
os.environ.setdefault("DATA_DIR", tempfile.mkdtemp(prefix="slipstream_intent_"))

from app import intent  # noqa: E402

# (utterance, user is on, [(intent, device or "", expected route prefix)])
CASES = [
    ("open youtube", "phone", [("open_app", "phone", "tool:open_on_phone")]),
    ("YouTube lo Arijit Singh songs pettu", "phone", [("open_app", "phone", "tool:open_on_phone")]),
    ("play arijit singh on youtube", "desktop", [("open_app", "desktop", "tool:open_on_laptop")]),
    ("Spotify pe lofi chalao", "phone", [("open_app", "phone", "tool:open_on_phone")]),
    ("open whatsapp on my laptop", "phone", [("open_app", "desktop", "tool:open_on_laptop")]),
    ("maps lo Gachibowli search cheyyi", "phone", [("open_app", "phone", "tool:open_on_phone")]),
    ("open swiggy", "phone", [("open_app", "phone", "tool:open_on_phone")]),
    ("open youtube and in the background find tomorrow's Hyderabad weather", "desktop",
     [("open_app", "desktop", "tool:open_on_laptop"), ("background_web", "", "tool:browse_in_background")]),
    ("find the cheapest flight to Bengaluru on Friday and get back to me", "phone",
     [("background_web", "", "tool:browse_in_background")]),
    ("prepare the Atlas weekly report on my PC tonight", "phone", [("device_task", "desktop", "tool:do_on_device")]),
    ("laptop lo invoice download chesi folder lo save cheyyi", "phone", [("device_task", "desktop", "tool:do_on_device")]),
    ("what's due this week", "phone", [("whats_due", "", "tool:whats_due")]),
    ("aaj kya hai mera schedule", "phone", [("whats_due", "", "tool:whats_due")]),
    ("when is my electricity bill due", "desktop", [("personal_recall", "", "tool:ask_memory")]),
    ("rent entha Raj uncle ki", "phone", [("personal_recall", "", "tool:ask_memory")]),
    ("dentist appointment eppudu", "phone", [("personal_recall", "", "tool:ask_memory")]),
    ("remember that my gym is at 6 am", "phone", [("remember", "", "tool:remember")]),
    ("gurthu pettuko, my car service is on Monday", "phone", [("remember", "", "tool:remember")]),
    ("remind me to pay rent on the 1st", "phone", [("reminder", "", "plan")]),
    ("Amma ki Diwali plans gurinchi message pampu", "phone", [("send_message", "", "plan")]),
    ("send the deck to Priya", "desktop", [("send_message", "", "plan")]),
    ("yes send it", "phone", [("approve", "", "tool:answer_approval")]),
    ("avunu", "phone", [("approve", "", "tool:answer_approval")]),
    ("haan kar do", "phone", [("approve", "", "tool:answer_approval")]),
    ("no don't send", "phone", [("decline", "", "tool:answer_approval")]),
    ("vaddu", "phone", [("decline", "", "tool:answer_approval")]),
    ("stop", "desktop", [("cancel", "", "tool:cancel")]),
    ("aapu", "phone", [("cancel", "", "tool:cancel")]),
    ("who won the match yesterday", "phone", [("web_search", "", "tool:search_web")]),
    ("when is my gym", "desktop", [("personal_recall", "", "tool:ask_memory")]),
    ("what did my landlord say about the rent increase", "phone", [("personal_recall", "", "tool:ask_memory")]),
    ("naa flight eppudu", "phone", [("personal_recall", "", "tool:ask_memory")]),
    ("what is the capital of Australia", "phone", [("web_search", "", "tool:search_web")]),
    ("search for best biryani near Kondapur", "phone", [("web_search", "", "tool:search_web")]),
    ("hello", "phone", [("smalltalk", "", "reply")]),
    ("check the Atlas tracker, make a status deck and email it to Priya", "desktop", [("task", "", "plan")]),
    ("యూట్యూబ్ లో పాటలు పెట్టు", "phone", [("open_app", "phone", "tool:open_on_phone")]),
    ("यूट्यूब पर गाने चलाओ", "phone", [("open_app", "phone", "tool:open_on_phone")]),
]


def run() -> dict:
    rows, ok_clauses, total, ok_utts = [], 0, 0, 0
    for text, on, expected in CASES:
        res = asyncio.run(intent.understand(text, on, use_llm=False))
        got = [(c["intent"], c["device"], c["route"]) for c in res["clauses"]]
        clause_ok = []
        for i, (ei, ed, er) in enumerate(expected):
            g = got[i] if i < len(got) else None
            good = bool(g and g[0] == ei and (not ed or g[1] == ed) and g[2].startswith(er))
            clause_ok.append(good)
        total += len(expected)
        ok_clauses += sum(clause_ok)
        utt_ok = all(clause_ok) and len(got) == len(expected)
        ok_utts += utt_ok
        rows.append({"text": text, "on": on, "expected": expected, "got": got, "ok": utt_ok, "ms": res["ms"]})
    summary = {"utterances": len(CASES), "utterance_accuracy": ok_utts / len(CASES), "clause_accuracy": ok_clauses / total,
               "p95_ms": sorted(r["ms"] for r in rows)[int(0.95 * (len(rows) - 1))]}
    (HERE / "results").mkdir(exist_ok=True)
    (HERE / "results" / "intent_eval.json").write_text(json.dumps({"summary": summary, "rows": rows}, ensure_ascii=False,
                                                                  indent=1), encoding="utf-8")
    return {"summary": summary, "rows": rows}


if __name__ == "__main__":
    out = run()
    s = out["summary"]
    print(f"\nIntent eval (rules tier, no model): {s['utterances']} commands")
    print(f"  whole-command accuracy {s['utterance_accuracy']:.0%} · clause accuracy {s['clause_accuracy']:.0%} · p95 {s['p95_ms']} ms")
    for r in out["rows"]:
        if not r["ok"]:
            print(f"  MISS [{r['on']}] {r['text']}\n       expected {r['expected']}\n       got      {r['got']}")
