"""Context engineering: what the model sees, built in layers with a budget per layer.

Order is deliberate. Stable things go first (cache-friendly prefix, rarely changes); volatile things last; the
request itself goes at the very end, closest to the answer.

  1. core       who the user is (user model: language, style, routines, priorities)        ~1.2k chars, stable
  2. world      devices online/offline + which one the user is on right now                     tiny, per call
  3. people     known people relevant to THIS request + their graph neighbourhood         ~1.5k
  4. memories   hybrid-recalled facts (BM25 + vectors), only current + trusted             ~2.5k
  5. pending    open commitments, ranked by the user's own priorities                       ~800
  6. session    this conversation across devices; old turns compressed, recent verbatim     ~3k
  7. recent     last finished tasks (what we just did)                                      ~600

Untrusted content (emails, web pages, notifications) never enters here as instructions: it is quarantined at write
time, and anything shared is wrapped in <shared_content>. Each build publishes a `context.built` event (sizes per
layer) for the trace page, so you can see exactly what the planner was given."""

from __future__ import annotations

import json

from . import db

BUDGET = {"core": 1200, "world": 300, "people": 1500, "memories": 2500, "pending": 800, "session": 3000, "recent": 600}


def _clip(s: str, n: int) -> str:
    return s if len(s) <= n else s[: n - 1].rsplit(" ", 1)[0] + "…"


def _people(query: str, snapshot: dict) -> str:
    from . import knowledge
    from .names import find_names
    try:
        _, hits = find_names(query)
    except Exception:
        hits = []
    ids = [e for h in hits for e in h.entity_ids]
    by_id = {p["id"]: p for p in snapshot.get("people", [])}
    lines = []
    for eid in dict.fromkeys(ids):
        p = by_id.get(eid)
        if not p:
            continue
        rel = knowledge.describe(knowledge.neighbors(eid, depth=1, limit=8))
        lines.append(f"- {p['name']} ({p.get('relationship') or 'contact'}; id {eid}"
                     f"{'; has phone' if p.get('has_phone') else ''})" + (": " + "; ".join(rel) if rel else ""))
    if any(len(h.entity_ids) > 1 for h in hits):
        lines.append("! A name matches more than one person: ask the user which one (offer the options).")
    others = [p for p in snapshot.get("people", []) if p["id"] not in ids][:25]
    if others:
        lines.append("Other people you know: " + ", ".join(f"{p['name']} ({p.get('relationship') or '-'})" for p in others))
    return "\n".join(lines)


def _session(session_id: str | None) -> str:
    from . import sessions
    turns = [t for t in sessions.transcript(session_id, 40) if t["role"] in ("user", "assistant") and t["text"]]
    if not turns:
        return ""
    recent, older = turns[-8:], turns[:-8]
    out = []
    if older:   # compress: first clause of each older turn, so long sessions stay cheap
        out.append("Earlier: " + " | ".join(f"{t['role'][0]}@{t['device'] or '?'}: {_clip(t['text'], 70)}" for t in older))
    out += [f"{t['role']} ({t['device'] or 'unknown device'}): {_clip(t['text'], 400)}" for t in recent]
    return "\n".join(out)


def build(task: dict, snapshot: dict | None = None, *, publish: bool = True) -> dict[str, str]:
    """Layers for the planner (and other agents). Returns {layer: text}; `render()` joins them."""
    from . import devices, knowledge, memory
    q = task["instruction"]
    snapshot = snapshot or memory.context_snapshot(q)
    dev = devices.status()
    world = ", ".join(f"{k}: {'online' if v['online'] else 'OFFLINE'}" for k, v in dev.items()) or "no devices registered"
    world += f". The user is on: {devices.active() or 'unknown'}; this request came from {task.get('origin_device') or 'unknown'}."
    if task.get("target_device"):
        world += f" It must run on: {task['target_device']}."
    mems = "\n".join(f"- [{m['category']}] {m['content']}" for m in snapshot.get("relevant_memories", []))
    pend = knowledge.prioritized(None)[:5]
    pending = "\n".join(f"- {x['title']} (score {x['score']}" + (f"; {', '.join(x['why'][:2])}" if x["why"] else "") + ")"
                        for x in pend)
    recent_rows = db.query("SELECT instruction, result FROM tasks WHERE id != ? AND status = 'COMPLETED' AND source != 'system' "
                           "ORDER BY created_at DESC LIMIT 3", [task.get("id", "")])
    recent = "\n".join(f"- {r['instruction'][:120]} -> {((r['result'] or {}).get('spoken') or '')[:160]}"
                       for r in reversed(recent_rows))
    profile = {k: v for k, v in (snapshot.get("profile") or {}).items() if v}
    core = knowledge.user_model_prompt(BUDGET["core"]) + (f"\nProfile:{json.dumps(profile, ensure_ascii=False)}" if profile else "")
    layers = {"core": core, "world": world,
              "people": _people(q, snapshot), "memories": mems, "pending": pending,
              "session": _session(task.get("session_id")), "recent": recent}
    layers = {k: _clip(v or "", BUDGET[k]) for k, v in layers.items()}
    if publish:
        from .events import bus
        bus.publish("context.built", {"chars": {k: len(v) for k, v in layers.items()},
                                      "total": sum(len(v) for v in layers.values()),
                                      "memories": [m["content"][:100] for m in snapshot.get("relevant_memories", [])][:6]},
                    task_id=task.get("id"), actor="context")
    return layers


TITLES = {"core": "WHO THE USER IS", "world": "DEVICES", "people": "PEOPLE IN THIS REQUEST",
          "memories": "RELEVANT MEMORIES (current, trusted)", "pending": "THEIR OPEN COMMITMENTS (ranked)",
          "session": "THIS SESSION'S CONVERSATION (all devices)", "recent": "WHAT YOU JUST DID"}


def render(layers: dict[str, str]) -> str:
    return "\n\n".join(f"## {TITLES[k]}\n{v}" for k, v in layers.items() if v)


def for_agent(role: str, layers: dict[str, str]) -> str:
    """Per-agent scoping: workers get only what their job needs (less noise, less leakage)."""
    keep = {"email": ("core", "people", "memories"), "comms": ("core", "people", "memories"),
            "research": ("core", "memories"), "browser": ("core", "world"), "webjob": ("core", "world"),
            "phone": ("core", "world", "people"), "reminder": ("core", "pending", "memories"),
            "document": ("core", "memories", "session"), "memory": ("core", "people", "memories")}.get(role, tuple(layers))
    return render({k: layers[k] for k in keep if k in layers})


def as_json(layers: dict[str, str]) -> str:
    return json.dumps(layers, ensure_ascii=False)
