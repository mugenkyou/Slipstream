"""Memory Agent: resolve the people/entities a task refers to and retrieve relevant personal context."""

from __future__ import annotations

from pydantic import BaseModel, Field

from .. import memory
from ..llm import llm
from .base import WorkerContext


class MemoryQuery(BaseModel):
    person_names: list[str] = Field(description="Names or nicknames of people referred to (as written/spoken, transliterated to Latin script)")
    search_queries: list[str] = Field(description="2-5 short English keyword queries for facts needed for this step")


SYSTEM = ("You extract lookup keys for a personal-memory search. The user may speak Telugu, Hindi, Tamil or "
          "English, often code-mixed. Transliterate Indian names to Latin script (e.g. 'రాజ్' -> 'Raj'). "
          "Never invent names that are not referenced.")


def _public(e: dict) -> dict:
    ids = e.get("identifiers") or {}
    return {"id": e["id"], "name": e["canonical_name"], "relationship": e.get("relationship", ""),
            "phone": ids.get("phone"), "email": ids.get("email"), "notes": e.get("notes", "")}


async def run(ctx: WorkerContext) -> dict:
    ctx.op("Understanding who and what this is about")
    full = f"Task: {ctx.task['instruction']}\nThis step: {ctx.instruction}"
    try:
        q = await llm.json(SYSTEM, full, MemoryQuery, tier="fast", max_tokens=800)
    except Exception:
        q = MemoryQuery(person_names=[], search_queries=[ctx.instruction])
    ctx.tool("memory.extract_keys", full, f"people={q.person_names} queries={q.search_queries}")

    people, unresolved = [], []
    for name in dict.fromkeys(n.strip() for n in q.person_names if n.strip()):
        ctx.op(f"Resolving '{name}' in your contacts")
        candidates = memory.resolve_person(name)
        ctx.tool("memory.resolve_entity", name, ", ".join(c["canonical_name"] for c in candidates) or "no match")
        if not candidates:
            unresolved.append(name)
        elif len(candidates) == 1:
            people.append(_public(candidates[0]))
        else:
            options = [{"id": c["id"], "label": c["canonical_name"],
                        "detail": " · ".join(x for x in [c.get("relationship"), c.get("notes", "")[:60]] if x)}
                       for c in candidates[:5]]
            choice = await ctx.ask_choice(f"Which {name} do you mean?", options)
            picked = next((c for c in candidates if c["id"] == choice), None)
            if picked:
                people.append(_public(picked))
                ctx.op(f"Using {picked['canonical_name']} for '{name}'")
            else:
                unresolved.append(name)

    ctx.op("Retrieving relevant memories")
    seen, facts = set(), []
    for query in [*q.search_queries, ctx.task["instruction"]]:
        for m in memory.search(query, limit=6):
            if m["id"] not in seen:
                seen.add(m["id"])
                facts.append({"id": m["id"], "content": m["content"], "source": m["source"], "category": m["category"]})
    facts = facts[:15]
    ctx.tool("memory.search", "; ".join(q.search_queries), f"{len(facts)} relevant memories")

    bits = []
    if people:
        bits.append("Resolved " + ", ".join(p["name"] for p in people))
    if unresolved:
        bits.append("Could not resolve " + ", ".join(unresolved))
    bits.append(f"{len(facts)} relevant facts")
    return {"summary": "; ".join(bits), "people": people, "unresolved": unresolved,
            "facts": facts, "profile": ctx.memory_context.get("profile", {})}
