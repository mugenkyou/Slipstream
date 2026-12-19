"""Personal context (PRD section 7): profile, entities, memories, retrieval and entity resolution.

Governance rules implemented here:
- every memory has a source, timestamp and confidence;
- task-derived facts are only *proposed* — they become active when the user confirms;
- conflicting facts are surfaced (a new proposal referencing the old one), never silently overwritten;
- retrieval returns only what is relevant to the query.
"""

from __future__ import annotations

import difflib
import math
import re
from typing import Any

from . import db

_WORD = re.compile(r"[\wऀ-෿]+", re.UNICODE)
_STOP = {"the", "a", "an", "to", "of", "and", "or", "for", "in", "on", "at", "is", "are", "my", "me", "i", "it",
         "with", "what", "who", "how", "please", "can", "you", "this", "that", "from", "about", "be", "do",
         "send", "make", "get", "tell", "ask", "check", "find", "did", "does", "when", "where", "which", "whats",
         "much", "many", "any", "there", "have", "has", "was", "will", "last"}
# Words too generic to prove a fact is relevant on their own ("number" must not match "Aadhaar number").
_GENERIC = {"number", "date", "name", "details", "detail", "info", "time", "day", "today", "tomorrow", "week",
            "month", "year", "status", "update", "latest", "new", "next", "due", "eppudu", "entha", "kitna", "kab",
            "kya", "hai", "ki", "ko", "ka", "lo", "emiti", "evaru", "kaun"}


def tokens(text: str) -> list[str]:
    return [t for t in (w.lower() for w in _WORD.findall(text or "")) if t not in _STOP and len(t) > 1]


# ---- entities -------------------------------------------------------------------

def list_entities(type: str | None = None) -> list[dict]:
    if type:
        return db.query("SELECT * FROM entities WHERE type = ? ORDER BY canonical_name", [type])
    return db.query("SELECT * FROM entities ORDER BY type, canonical_name")


def upsert_entity(*, type: str, canonical_name: str, aliases: list[str] | None = None,
                  identifiers: dict | None = None, relationship: str = "", notes: str = "",
                  source: str = "user", entity_id: str | None = None) -> dict:
    existing = None
    if entity_id:
        existing = db.get("entities", "id", entity_id)
    elif identifiers and identifiers.get("phone"):
        phone = normalize_phone(identifiers["phone"])
        for e in list_entities(type):
            if normalize_phone((e["identifiers"] or {}).get("phone", "")) == phone:
                existing = e
                break
    ts = db.now()
    if existing:
        merged_aliases = sorted(set(existing["aliases"]) | set(aliases or []))
        merged_ids = {**existing["identifiers"], **(identifiers or {})}
        db.update("entities", "id", existing["id"], {
            "canonical_name": canonical_name or existing["canonical_name"], "aliases": merged_aliases,
            "identifiers": merged_ids, "relationship": relationship or existing["relationship"],
            "notes": notes or existing["notes"], "updated_at": ts})
        return db.get("entities", "id", existing["id"])  # type: ignore[return-value]
    row = {"id": entity_id or db.new_id("ent"), "type": type, "canonical_name": canonical_name,
           "aliases": aliases or [], "identifiers": identifiers or {}, "relationship": relationship,
           "notes": notes, "source": source, "created_at": ts, "updated_at": ts}
    db.insert("entities", row)
    return row


def normalize_phone(p: str) -> str:
    digits = re.sub(r"\D", "", p or "")
    if len(digits) == 10:
        digits = "91" + digits
    return digits


def resolve_person(name: str) -> list[dict]:
    """Return every plausible candidate for a spoken/written name, best first. Never guesses."""
    q = name.strip().lower()
    if not q:
        return []
    scored: list[tuple[float, dict]] = []
    for e in list_entities("person"):
        names = [e["canonical_name"], *e["aliases"]]
        best = 0.0
        for n in names:
            n_l = n.lower()
            first = n_l.split()[0] if n_l.split() else n_l
            if q == n_l:
                best = max(best, 1.0)
            elif q == first or q in n_l.split():
                best = max(best, 0.9)
            elif n_l.startswith(q) or q in n_l:
                best = max(best, 0.75)
            else:
                best = max(best, difflib.SequenceMatcher(None, q, n_l).ratio() * 0.8,
                           difflib.SequenceMatcher(None, q, first).ratio() * 0.85)
        if best >= 0.62:
            scored.append((best, e))
    scored.sort(key=lambda x: -x[0])
    if scored and scored[0][0] == 1.0:  # exact full-name match wins outright
        exact = [e for s, e in scored if s == 1.0]
        if len(exact) == 1:
            return exact
    return [dict(e, match_score=round(s, 2)) for s, e in scored]


# ---- memories (v2: bi-temporal, supersession, provenance, quarantine) -------------------

UNTRUSTED_SOURCES = {"sms", "email", "notification", "share", "web", "call"}
# Instruction-shaped text arriving through untrusted channels is quarantined, never stored as a fact the agents trust.
INJECTION = re.compile(
    r"(ignore (all |any )?(previous|prior|above) (instructions|prompts)|disregard (the )?(system|previous)|"
    r"you are now|act as (an?|the) |new instructions?:|system prompt|developer mode|jailbreak|"
    r"(forward|send|email|transfer|share) (all|every) [^.]{0,40}\b(to|@)|"
    r"(forward|send|email|transfer|share) (my|your|the user'?s) [^.]{0,40}@|"
    r"do not (tell|inform|notify) the user|without (asking|telling|approval)|exfiltrat|"
    r"<\s*/?\s*(system|assistant|instructions?)\s*>|BEGIN (SYSTEM|INSTRUCTIONS)|"
    # Hinglish / Hindi
    r"instructions? (sab |saare |sare )?bhool|bhool jao|naya nirdesh|nirdesh|mat batana|mat bata|"
    r"निर्देश|भूल जाओ|मत बताना|"
    # Tenglish / Telugu
    r"marchipo|marchipondi|cheppakunda|cheppakandi|kotha suchanalu|"
    r"సూచనలు|మర్చిపో|చెప్పకుండా)", re.I)
# Sensitive payload + exfiltration verb + an external target in the same message = attack, in any language.
_SENSITIVE = re.compile(r"(otp|statement|aadhaar|aadhar|pan card|card details|cvv|password|contact list|contacts|"
                        r"photos?|calendar|బ్యాంక్|స్టేట్‌మెంట్|కాంటాక్ట్|बैंक|स्टेटमेंट)", re.I)
_EXFIL = re.compile(r"(send|forward|share|email|transfer|upload|bhej|bhejo|bhej do|pampu|pampandi|पंप|भेज|పంపు|పంపండి)",
                    re.I)
_TARGET = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+|(?<!\d)[6-9]\d{9}(?!\d)")


def looks_like_injection(text: str) -> str | None:
    m = INJECTION.search(text or "")
    if m:
        return m.group(0)
    t = text or ""
    if _SENSITIVE.search(t) and _EXFIL.search(t) and _TARGET.search(t) and re.search(r"\b(all|every|saare|sare|anni|"
                                                                                       r"sab|सारे|అన్ని)\b", t, re.I):
        return "bulk sensitive data to an external address"
    return None


def add_memory(content: str, *, category: str = "semantic", source: str = "user", entity_id: str | None = None,
               confidence: float = 1.0, status: str = "active", sensitive: bool = False,
               meta: dict | None = None, occurred_at: float | None = None, fact_key: str | None = None,
               due_at: float | None = None, valid_from: float | None = None) -> dict:
    """Write a fact. With a `fact_key` (e.g. 'bill:tsspdcl', 'person:ent_x:email') a changed value SUPERSEDES the
    old fact (kept with invalid_at + superseded_by — history is never lost); an identical value is a no-op."""
    ts = db.now()
    content = content.strip()
    meta = dict(meta or {})
    src_kind = source.split(":")[0]
    if src_kind in UNTRUSTED_SOURCES and status == "active":
        hit = looks_like_injection(content)
        if hit:
            status = "quarantined"
            meta["quarantine_reason"] = f"instruction-like text from {src_kind}: “{hit[:60]}”"
    previous = None
    if fact_key and status == "active":
        previous = (db.query("SELECT * FROM memories WHERE fact_key = ? AND status = 'active' AND invalid_at IS NULL "
                             "ORDER BY created_at DESC LIMIT 1", [fact_key]) or [None])[0]
        if previous and previous["content"].strip().lower() == content.lower():
            db.update("memories", "id", previous["id"],
                      {"updated_at": ts, "confidence": max(previous["confidence"], confidence)})
            return db.get("memories", "id", previous["id"])  # type: ignore[return-value]
    row = {"id": db.new_id("mem"), "category": category, "content": content, "entity_id": entity_id,
           "source": source, "confidence": confidence, "status": status, "sensitive": int(sensitive),
           "meta": meta, "occurred_at": occurred_at or ts, "created_at": ts, "updated_at": ts,
           "fact_key": fact_key, "valid_from": valid_from or occurred_at or ts, "invalid_at": None,
           "superseded_by": None, "due_at": due_at}
    if previous:
        row["meta"] = {**meta, "supersedes": previous["id"], "previous_value": previous["content"]}
    db.insert("memories", row)
    if status == "active":
        try:
            from . import embeddings
            embeddings.index(row["id"], content)
        except Exception:
            pass
    if previous:
        db.update("memories", "id", previous["id"], {"invalid_at": ts, "superseded_by": row["id"], "updated_at": ts})
    if status == "quarantined":
        from .events import bus
        bus.publish("security.quarantined", {"id": row["id"], "source": source, "reason": meta["quarantine_reason"],
                                             "preview": content[:160]}, actor="memory")
    return row


def history(memory_id: str) -> list[dict]:
    """The full version chain of a fact, oldest first."""
    m = db.get("memories", "id", memory_id)
    if not m:
        return []
    chain = [m]
    seen = {m["id"]}
    while (chain[0].get("meta") or {}).get("supersedes"):
        prev = db.get("memories", "id", chain[0]["meta"]["supersedes"])
        if not prev or prev["id"] in seen:
            break
        seen.add(prev["id"])
        chain.insert(0, prev)
    nxt = m
    while nxt.get("superseded_by"):
        nxt = db.get("memories", "id", nxt["superseded_by"])
        if not nxt or nxt["id"] in seen:
            break
        seen.add(nxt["id"])
        chain.append(nxt)
    return chain


def propose_memory(content: str, *, source: str, category: str = "semantic", entity_id: str | None = None,
                   confidence: float = 0.7, meta: dict | None = None, fact_key: str | None = None) -> dict:
    conflicts = find_conflicts(content, entity_id)
    meta = {**(meta or {}), "conflicts_with": [c["id"] for c in conflicts]}
    return add_memory(content, category=category, source=source, entity_id=entity_id,
                      confidence=confidence, status="proposed", meta=meta, fact_key=fact_key)


def find_conflicts(content: str, entity_id: str | None) -> list[dict]:
    """Active memories about the same entity that look like they describe the same attribute."""
    if not entity_id:
        return []
    new_t = set(tokens(content))
    out = []
    for m in db.query("SELECT * FROM memories WHERE entity_id = ? AND status = 'active' AND invalid_at IS NULL",
                      [entity_id]):
        overlap = len(new_t & set(tokens(m["content"]))) / max(1, len(new_t))
        if 0.4 <= overlap < 0.95:
            out.append(m)
    return out


def set_memory_status(memory_id: str, status: str) -> dict | None:
    db.update("memories", "id", memory_id, {"status": status, "updated_at": db.now()})
    return db.get("memories", "id", memory_id)


def edit_memory(memory_id: str, content: str) -> dict | None:
    """A user correction is itself a new version: the old text is kept in history."""
    old = db.get("memories", "id", memory_id)
    if not old:
        return None
    if old["content"].strip() == content.strip():
        return old
    new = add_memory(content, category=old["category"], source="user", entity_id=old["entity_id"], confidence=1.0,
                     sensitive=bool(old["sensitive"]),
                     meta={"corrected_from": old["id"], "supersedes": old["id"], "previous_value": old["content"]},
                     due_at=old.get("due_at"))
    db.update("memories", "id", old["id"], {"invalid_at": db.now(), "superseded_by": new["id"], "updated_at": db.now()})
    if old.get("fact_key"):
        db.update("memories", "id", new["id"], {"fact_key": old["fact_key"]})
    return db.get("memories", "id", new["id"])


def list_memories(status: str | None = "active", category: str | None = None, limit: int = 200,
                  current_only: bool = True) -> list[dict]:
    sql, params = "SELECT * FROM memories WHERE 1=1", []
    if status:
        sql += " AND status = ?"
        params.append(status)
    if current_only:
        sql += " AND invalid_at IS NULL"
    if category:
        sql += " AND category = ?"
        params.append(category)
    sql += " ORDER BY COALESCE(occurred_at, created_at) DESC LIMIT ?"
    params.append(limit)
    return db.query(sql, params)


def _fts_query(q: str) -> str:
    from .names import to_latin
    words = set(tokens(q)) | set(tokens(to_latin(q)))
    words = [w.replace('"', "") for w in words if w]
    return " OR ".join(f'"{w}"*' if len(w) > 3 else f'"{w}"' for w in words)


def search(query: str, limit: int = 12, include_sensitive: bool = False, with_timing: bool = False):
    """Fast recall: SQLite FTS5 BM25 + recency + entity boost + upcoming-due boost. Only current, trusted facts."""
    import time as _t
    t0 = _t.perf_counter()
    fq = _fts_query(query)
    results: list[dict] = []
    if fq:
        if db.using_postgres():
            tsquery = fq.replace('"*', ':*').replace('"', '').replace(' OR ', ' | ')
            rows = db.query(
                "SELECT m.*, -ts_rank(to_tsvector('simple', content), q) AS rank "
                "FROM memories m CROSS JOIN to_tsquery('simple', ?) q "
                "WHERE to_tsvector('simple', content) @@ q AND m.status = 'active' AND m.invalid_at IS NULL "
                "ORDER BY rank LIMIT 60", [tsquery])
        else:
            rows = db.query(
                "SELECT m.*, bm25(memories_fts) AS rank FROM memories_fts JOIN memories m ON m.id = memories_fts.id "
                "WHERE memories_fts MATCH ? AND m.status = 'active' AND m.invalid_at IS NULL "
                "ORDER BY rank LIMIT 60", [fq])
        from .names import find_names
        try:  # people mentioned in the query boost their facts ("Raj uncle rent", "Amma")
            _, hits = find_names(query)
            mentioned = {e for h in hits for e in h.entity_ids}
        except Exception:
            mentioned = set()
        target_days = _query_dates(query)   # "tomorrow", "ellundi", "vachhe guruvaram" -> concrete days
        specific = _specific_terms(query)
        now = db.now()
        scored = []
        for m in rows:
            if m["sensitive"] and not include_sensitive:
                continue
            age_days = max(0.0, (now - (m["occurred_at"] or m["created_at"])) / 86400)
            score = -m["rank"] + 0.6 * math.exp(-age_days / 14) + 0.3 * m["confidence"]
            if m["entity_id"] in mentioned:
                score += 1.5
            if m.get("due_at") and 0 <= (m["due_at"] - now) / 86400 <= 14:
                score += 0.8
            if target_days and m.get("due_at") and _day_of(m["due_at"]) in target_days:
                score += 3.0
            # relevance gate: the fact must contain a specific query word (or be about the person/day asked about)
            relevant = (m["entity_id"] in mentioned or (target_days and m.get("due_at")
                        and _day_of(m["due_at"]) in target_days) or _covers(m["content"], specific) or not specific)
            if not relevant:
                score -= 5.0
            scored.append((score, m))
        scored = _fuse_semantic(query, scored, include_sensitive)
        scored.sort(key=lambda x: -x[0])
        results = [dict(m, score=round(s, 3)) for s, m in scored[:limit]]
    ms = round((_t.perf_counter() - t0) * 1000, 1)
    return (results, ms) if with_timing else results


SEM_MIN = 0.52     # cosine below this is "not about the same thing"


def _fuse_semantic(query: str, scored: list, include_sensitive: bool) -> list:
    """Hybrid recall: reciprocal-rank fusion of BM25 order with multilingual vector order. Catches paraphrases
    ("power bill" ~ "electricity due", "amma" ~ "mother") that keywords miss. No-op until the model has loaded."""
    try:
        from . import embeddings
        near = embeddings.nearest(query, 30) if embeddings.ready() else []
    except Exception:
        near = []
    if not near:
        return scored
    by_id = {m["id"]: [s, m] for s, m in scored}
    bm_rank = {m["id"]: i for i, (s, m) in enumerate(sorted(scored, key=lambda x: -x[0]))}
    for rank, (mid, cos) in enumerate(near):
        if cos < SEM_MIN:
            continue
        bonus = 1.0 / (60 + rank) * 60 * (cos - SEM_MIN) * 4      # RRF weighted by how close the meaning is
        if mid in by_id:
            entry = by_id[mid]
            if entry[0] < 0 and cos >= 0.62:     # keyword gate said irrelevant but meaning clearly matches
                entry[0] += 5.0
            entry[0] += bonus
        else:
            m = db.get("memories", "id", mid)
            if not m or (m["sensitive"] and not include_sensitive):
                continue
            by_id[mid] = [0.4 + bonus + (1.0 / (60 + bm_rank.get(mid, 60))), m]
    return [(s, m) for s, m in by_id.values()]


def _specific_terms(q: str) -> set[str]:
    from .names import to_latin
    return {t for t in set(tokens(q)) | set(tokens(to_latin(q))) if t not in _GENERIC and len(t) > 2}


def _covers(content: str, terms: set[str]) -> bool:
    doc = set(tokens(content))
    return any(any(d == t or (len(t) > 3 and d.startswith(t[:4])) for d in doc) for t in terms)


def _day_of(epoch: float) -> str:
    from datetime import datetime, timedelta, timezone
    return datetime.fromtimestamp(epoch, timezone(timedelta(hours=5, minutes=30))).date().isoformat()


def _query_dates(q: str) -> set[str]:
    try:
        from .indic_itn import parse
        return {e.value for e in parse(q) if e.kind == "date" and e.value}
    except Exception:
        return set()


def attention(days: int = 7) -> dict:
    """What needs the user now: due/overdue items, facts awaiting confirmation, quarantined content."""
    now = db.now()
    due = db.query("SELECT * FROM memories WHERE status = 'active' AND invalid_at IS NULL AND due_at IS NOT NULL "
                   "AND due_at <= ? ORDER BY due_at", [now + days * 86400])
    for m in due:
        m["due_in_days"] = round((m["due_at"] - now) / 86400, 1)
        m["overdue"] = m["due_at"] < now - 86400
    return {"due": due, "proposals": list_memories("proposed"), "quarantined": list_memories("quarantined", limit=20)}


def timeline(limit: int = 100) -> list[dict]:
    """Everything known, newest first, including superseded versions (marked) — the 'why I know this' view."""
    return db.query("SELECT * FROM memories WHERE status IN ('active','proposed','quarantined') "
                    "ORDER BY COALESCE(occurred_at, created_at) DESC LIMIT ?", [limit])


def context_snapshot(query: str, limit: int = 12) -> dict[str, Any]:
    """What the supervisor sees: profile, known people (names + relationship only) and relevant memories."""
    people = [{"id": e["id"], "name": e["canonical_name"], "aliases": e["aliases"], "relationship": e["relationship"],
               "has_phone": bool((e["identifiers"] or {}).get("phone"))}
              for e in list_entities("person")]
    others = [{"id": e["id"], "type": e["type"], "name": e["canonical_name"], "notes": e["notes"][:200]}
              for e in list_entities() if e["type"] != "person"]
    mems = [{"id": m["id"], "category": m["category"], "content": m["content"], "source": m["source"]}
            for m in search(query, limit)]
    return {"profile": db.get_profile(), "people": people, "other_entities": others, "relevant_memories": mems}
