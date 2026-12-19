"""Memory beyond a table of facts: a lightweight knowledge graph, a user model, and commitments — all in SQLite.

relations    (subject) -[predicate]-> (object), bi-temporal (valid_from / invalid_at), sourced. A cheap knowledge
             graph: "<person> -works_on-> <project>", "<person> -manager_of-> me". Single-valued predicates
             supersede (history kept), multi-valued ones accumulate.
user model   one compact JSON document about the user: priorities, routines, preferences, people weights. Small enough
             to put in every prompt; editable; rebuilt by consolidation.
commitments  everything the user asked for or promised, or others promised them: what, for whom, due, device,
             importance, status. The queue behind "do all the pending tasks", ranked by the prioritiser.
"""

from __future__ import annotations

import json
import math
from typing import Any

from . import db
from .events import bus

SCHEMA = """
CREATE TABLE IF NOT EXISTS relations (
    id TEXT PRIMARY KEY,
    subject TEXT NOT NULL,          -- entity id, or 'me'
    predicate TEXT NOT NULL,        -- works_on, manager_of, family_of, prefers, owes, lives_in ...
    object TEXT NOT NULL,           -- entity id or a literal value
    object_is_entity INTEGER NOT NULL DEFAULT 1,
    valid_from REAL NOT NULL,
    invalid_at REAL,
    source TEXT NOT NULL,
    confidence REAL NOT NULL DEFAULT 1.0,
    created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_rel_subject ON relations(subject);
CREATE INDEX IF NOT EXISTS idx_rel_object ON relations(object);
CREATE TABLE IF NOT EXISTS user_model (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    doc TEXT NOT NULL,
    updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS commitments (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    detail TEXT NOT NULL DEFAULT '',
    kind TEXT NOT NULL DEFAULT 'task',        -- task | my_promise | promise_to_me | reminder
    person TEXT,                              -- entity id it concerns
    due_at REAL,
    device TEXT,                              -- phone | desktop | NULL (anywhere)
    importance INTEGER NOT NULL DEFAULT 3,    -- 1..5
    effort INTEGER NOT NULL DEFAULT 2,        -- 1 quick .. 5 long
    status TEXT NOT NULL DEFAULT 'open',      -- open | running | done | dropped
    task_id TEXT,
    session_id TEXT,
    source TEXT NOT NULL DEFAULT 'conversation',
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_commit_status ON commitments(status);
"""
SINGLE_VALUED = {"manager_of", "lives_in", "works_at", "phone", "email", "rent_amount", "role", "birthday"}

DEFAULT_USER_MODEL: dict[str, Any] = {
    "identity": {"name": "", "call_me": "", "city": "", "languages": ["en-IN"], "work": "", "about": ""},
    "priorities": {"work": 3, "family": 4, "health": 4, "money": 4, "personal": 2},
    "people_weights": {},             # entity id -> 1..5 (how much this person matters)
    "routines": [],                   # "gym 6 AM weekdays", "standup Tue 11 AM"
    "preferences": {"auto_background": True, "channel": "email", "reply_language": "match", "quiet_hours": "23:00-07:00"},
    "communication_style": "",
    "constraints": [],                # "never pay without asking", "no calls after 10 PM"
}


def init() -> None:
    db.conn().executescript(SCHEMA)


# ---- user model ---------------------------------------------------------------------------------------
def user_model() -> dict:
    init()
    row = db.query("SELECT doc FROM user_model WHERE id = 1")
    if not row:
        return json.loads(json.dumps(DEFAULT_USER_MODEL))
    doc = row[0]["doc"]
    return json.loads(doc) if isinstance(doc, str) else doc


def update_user_model(patch: dict, source: str = "user") -> dict:
    """Deep-merge a patch into the user model and record the change."""
    model = user_model()

    def merge(a: dict, b: dict) -> dict:
        for k, v in b.items():
            if isinstance(v, dict) and isinstance(a.get(k), dict):
                merge(a[k], v)
            elif isinstance(v, list) and isinstance(a.get(k), list):
                a[k] = list(dict.fromkeys(a[k] + v))
            else:
                a[k] = v
        return a
    model = merge(model, patch)
    init()
    db.execute("INSERT INTO user_model (id, doc, updated_at) VALUES (1, ?, ?) ON CONFLICT(id) DO UPDATE SET doc = excluded.doc, "
               "updated_at = excluded.updated_at", [json.dumps(model, ensure_ascii=False), db.now()])
    bus.publish("memory.user_model", {"patch": patch, "source": source}, actor="memory")
    return model


def learned_user_model() -> dict:
    """Only what differs from the factory defaults: the things actually learned from, or told by, this user."""
    def diff(cur, base):
        out = {}
        for k, v in (cur or {}).items():
            b = (base or {}).get(k)
            if isinstance(v, dict):
                d = diff(v, b if isinstance(b, dict) else {})
                if d:
                    out[k] = d
            elif v not in (b, "", [], None):
                out[k] = v
        return out
    return diff(user_model(), DEFAULT_USER_MODEL)


def user_model_prompt(max_chars: int = 1200) -> str:
    """Compact rendering for prompts (keeps the stable part cacheable)."""
    m = user_model()
    parts = []
    idt = {k: v for k, v in m.get("identity", {}).items() if v}
    if idt:
        parts.append("identity: " + json.dumps(idt, ensure_ascii=False))
    parts.append("priorities (1-5): " + json.dumps(m.get("priorities", {})))
    if m.get("routines"):
        parts.append("routines: " + "; ".join(m["routines"][:8]))
    parts.append("preferences: " + json.dumps(m.get("preferences", {}), ensure_ascii=False))
    if m.get("constraints"):
        parts.append("constraints: " + "; ".join(m["constraints"][:8]))
    if m.get("communication_style"):
        parts.append("style: " + m["communication_style"])
    return "\n".join(parts)[:max_chars]


# ---- relations (lightweight knowledge graph) ----------------------------------------------------
def add_relation(subject: str, predicate: str, obj: str, *, source: str, object_is_entity: bool = True,
                 confidence: float = 1.0) -> dict:
    init()
    predicate = predicate.strip().lower().replace(" ", "_")
    ts = db.now()
    same = db.query("SELECT * FROM relations WHERE subject = ? AND predicate = ? AND invalid_at IS NULL", [subject, predicate])
    if any(r["object"] == obj for r in same):
        return next(r for r in same if r["object"] == obj)
    if predicate in SINGLE_VALUED:
        for r in same:   # supersede: keep history
            db.update("relations", "id", r["id"], {"invalid_at": ts})
    row = {"id": db.new_id("rel"), "subject": subject, "predicate": predicate, "object": obj,
           "object_is_entity": int(object_is_entity), "valid_from": ts, "invalid_at": None, "source": source,
           "confidence": confidence, "created_at": ts}
    db.insert("relations", row)
    bus.publish("memory.relation", {"subject": subject, "predicate": predicate, "object": obj}, actor="memory")
    return row


def neighbors(entity_id: str, depth: int = 2, limit: int = 30) -> list[dict]:
    """Facts around an entity (both directions, up to `depth` hops) — graph context for prompts."""
    init()
    rows = db.query("""
        WITH RECURSIVE walk(node, d) AS (
            SELECT ?, 0
            UNION
            SELECT CASE WHEN r.subject = walk.node THEN r.object ELSE r.subject END, walk.d + 1
            FROM relations r JOIN walk ON (r.subject = walk.node OR (r.object = walk.node AND r.object_is_entity = 1))
            WHERE r.invalid_at IS NULL AND walk.d < ?
        )
        SELECT DISTINCT r.* FROM relations r JOIN walk ON (r.subject = walk.node OR r.object = walk.node)
        WHERE r.invalid_at IS NULL LIMIT ?""", [entity_id, depth, limit])
    return rows


def describe(rows: list[dict]) -> list[str]:
    names = {e["id"]: e["canonical_name"] for e in db.query("SELECT id, canonical_name FROM entities")}
    names["me"] = "the user"
    return [f"{names.get(r['subject'], r['subject'])} {r['predicate'].replace('_', ' ')} "
            f"{names.get(r['object'], r['object']) if r['object_is_entity'] else r['object']}" for r in rows]


# ---- commitments + prioritiser ------------------------------------------------------------------
def add_commitment(title: str, *, detail: str = "", kind: str = "task", person: str | None = None,
                   due_at: float | None = None, device: str | None = None, importance: int = 3, effort: int = 2,
                   session_id: str | None = None, task_id: str | None = None, source: str = "conversation") -> dict:
    init()
    ts = db.now()
    row = {"id": db.new_id("cmt"), "title": title.strip()[:300], "detail": detail[:2000], "kind": kind, "person": person,
           "due_at": due_at, "device": device, "importance": max(1, min(5, importance)), "effort": max(1, min(5, effort)),
           "status": "open", "task_id": task_id, "session_id": session_id, "source": source, "created_at": ts,
           "updated_at": ts}
    db.insert("commitments", row)
    bus.publish("commitment.added", {"title": row["title"], "device": device, "importance": row["importance"]}, actor="memory")
    return row


def set_commitment(cid: str, **values) -> None:
    values["updated_at"] = db.now()
    db.update("commitments", "id", cid, values)


def open_commitments(device: str | None = None) -> list[dict]:
    init()
    rows = db.query("SELECT * FROM commitments WHERE status = 'open' ORDER BY created_at")
    return [r for r in rows if device is None or r["device"] in (None, "", device)]


WEIGHTS = {"deadline": 0.35, "importance": 0.30, "person": 0.15, "effort": 0.10, "age": 0.10}


def score(c: dict, model: dict | None = None, now: float | None = None) -> tuple[float, list[str]]:
    """Personalised priority, every term 0..1 (explainable — returns the reasons):
       0.35 deadline + 0.30 importance (+ the user's category priority) + 0.15 who it's for + 0.10 quick win
       + 0.10 age (nothing starves) + 0.15 if it's a promise to someone."""
    model = model or user_model()
    now = now or db.now()
    w = {**WEIGHTS, **(model.get("task_weights") or {})}
    reasons = []
    if c.get("due_at"):
        hours = (c["due_at"] - now) / 3600
        urgency = 1.0 if hours < 0 else math.exp(-hours / 48)
        reasons.append("overdue" if hours < 0 else (f"due in {hours:.0f} h" if hours < 48 else f"due in {hours / 24:.0f} days"))
    else:
        urgency = 0.2
    cat = _category(c)
    cat_w = (model.get("priorities") or {}).get(cat, 3)
    importance = min(1.0, (c.get("importance", 3) / 5) * (0.8 + 0.1 * cat_w))
    if cat_w >= 4:
        reasons.append(f"{cat} matters to you")
    pw = (model.get("people_weights") or {}).get(c.get("person") or "", 0)
    person = pw / 5 if pw else 0.3
    if pw >= 4:
        reasons.append("for someone important to you")
    effort = 1 - min(c.get("effort", 2), 5) / 5
    if c.get("effort", 2) <= 1:
        reasons.append("quick win")
    age = min((now - c.get("created_at", now)) / 86400 / 14, 1.0)
    s = (w["deadline"] * urgency + w["importance"] * importance + w["person"] * person + w["effort"] * effort
         + w["age"] * age)
    if c.get("kind") == "my_promise":
        s += 0.15
        reasons.append("you promised this")
    return round(s, 3), reasons


def _category(c: dict) -> str:
    t = (c.get("title", "") + " " + c.get("detail", "")).lower()
    for cat, words in (("money", ("pay", "bill", "rent", "emi", "invoice", "₹", "bank", "transfer")),
                       ("work", ("report", "deck", "meeting", "client", "sprint", "atlas", "email", "review")),
                       ("family", ("amma", "mom", "dad", "nanna", "family", "wife", "brother", "sister")),
                       ("health", ("doctor", "dentist", "gym", "medicine", "hospital"))):
        if any(w in t for w in words):
            return cat
    return "personal"


def prioritized(device: str | None = None) -> list[dict]:
    """Highest score first; within 0.05 of each other, the quicker task goes first."""
    model = user_model()
    out = []
    for c in open_commitments(device):
        s, why = score(c, model)
        out.append({**c, "score": s, "why": why})
    out.sort(key=lambda x: (-round(x["score"] / 0.05), x.get("effort", 2), -x["score"]))
    return out


# ---- write path: one structured extraction per user turn (non-blocking) -------------------------------
from typing import Literal as _L  # noqa: E402

from pydantic import BaseModel, Field  # noqa: E402


class XFact(BaseModel):
    text: str = Field(description="The fact as one plain English sentence")
    subject: str = Field(description="'me' for the user, else the person/organisation/project name as said")
    predicate: str = Field(description="snake_case relation, e.g. works_on, manager_of, mother_of, prefers, lives_in, owes, rent_amount")
    object: str = Field(description="The other person/thing, or a literal value")
    object_is_entity: bool = Field(description="True if object is a person/organisation/project")


class XCommitment(BaseModel):
    title: str = Field(description="Imperative, self-contained, e.g. 'Prepare the weekly report'")
    kind: _L["task", "my_promise", "promise_to_me", "reminder"]
    person: str | None = Field(default=None, description="Who it concerns, as named")
    due: str | None = Field(default=None, description="ISO date/time if stated or clearly implied")
    device: _L["phone", "desktop", ""] = ""
    importance: int = Field(ge=1, le=5, description="1 trivial .. 5 critical, from the user's words")
    effort: int = Field(ge=1, le=5, description="1 a minute .. 5 hours")


class XKV(BaseModel):
    key: str
    value: str


class XProfile(BaseModel):
    routines: list[str] = Field(default_factory=list, description="Recurring habits, e.g. 'gym 6 AM weekdays'")
    preferences: list[XKV] = Field(default_factory=list)
    constraints: list[str] = Field(default_factory=list, description="Rules the user set, e.g. 'no calls after 10 PM'")
    important_people: list[XKV] = Field(default_factory=list, description="name -> importance 1..5 when clear")
    communication_style: str = ""


class Extraction(BaseModel):
    facts: list[XFact] = Field(default_factory=list)
    commitments: list[XCommitment] = Field(default_factory=list,
                                           description="ONLY things for later or promises — not what is being done right now")
    profile: XProfile = Field(default_factory=XProfile)


EXTRACT_SYSTEM = """You maintain a personal assistant's memory of ONE user (Indian; may mix Telugu/Hindi/English).
From the user's latest message (with recent conversation for context), extract only durable, useful information:
facts about people/relationships/things, commitments for LATER (asked, promised, reminders), and profile signals
(routines, preferences, constraints, who matters). Return empty lists when there is nothing durable. Never invent.
Today is {today}."""


async def extract_turn(text: str, *, device: str = "", session_id: str | None = None, context: str = "",
                       whole: bool = False) -> dict:
    from datetime import datetime, timedelta, timezone

    from . import intent, memory
    from .llm import llm
    if not text.strip() or memory.looks_like_injection(text) or not llm.active():
        return {"skipped": True}
    clause = intent.classify_clause(text, device)
    if not whole and (clause.intent == "smalltalk" or (clause.intent == "open_app" and not clause.slots.get("query")
                                                       and len(intent.split_clauses(text)) == 1)):
        return {"skipped": True}
    ist = timezone(timedelta(hours=5, minutes=30))
    x = await llm.json(EXTRACT_SYSTEM.format(today=datetime.now(ist).strftime("%A %d %b %Y")),
                       (f"Whole conversation (extract from the USER's side; assistant lines are context only):\n{context[-9000:]}"
                        if whole else f"Recent conversation:\n{context[-2000:]}\n\nLatest user message ({device or 'unknown device'}): {text}"),
                       Extraction, tier="fast", max_tokens=2500 if whole else 1500, reasoning="off")

    def ent(name: str) -> str | None:
        if not name or name.lower() in ("me", "i", "user", "myself"):
            return "me"
        c = memory.resolve_person(name)
        return c[0]["id"] if len(c) == 1 else None

    out = {"facts": 0, "relations": 0, "commitments": 0, "profile": False}
    for f in x.facts[:20 if whole else 8]:
        s = ent(f.subject) or f.subject
        o = (ent(f.object) or f.object) if f.object_is_entity else f.object
        memory.add_memory(f.text, category="semantic", source=f"conversation:{device or 'unknown'}",
                          entity_id=s if s not in ("me",) and s.startswith("ent_") else None,
                          fact_key=f"{s}:{f.predicate}" if f.predicate in SINGLE_VALUED else None, confidence=0.8)
        add_relation(s, f.predicate, o, source="conversation", object_is_entity=f.object_is_entity and o.startswith(("ent_", "me")),
                     confidence=0.8)
        out["facts"] += 1
        out["relations"] += 1
    for cm in x.commitments[:10 if whole else 5]:
        due = None
        if cm.due:
            try:
                d = datetime.fromisoformat(cm.due)
                due = (d if d.tzinfo else d.replace(tzinfo=ist)).timestamp()
            except ValueError:
                due = None
        p = ent(cm.person) if cm.person else None
        add_commitment(cm.title, kind=cm.kind, person=p if p and p != "me" else None, due_at=due, device=cm.device or None,
                       importance=cm.importance, effort=cm.effort, session_id=session_id, source=f"said on {device or 'a device'}")
        out["commitments"] += 1
    pr = x.profile
    patch: dict = {}
    if pr.routines:
        patch["routines"] = pr.routines
    if pr.constraints:
        patch["constraints"] = pr.constraints
    if pr.preferences:
        patch["preferences"] = {kv.key: kv.value for kv in pr.preferences}
    if pr.communication_style:
        patch["communication_style"] = pr.communication_style
    if pr.important_people:
        weights = {}
        for kv in pr.important_people:
            e = ent(kv.key)
            if e and e != "me":
                try:
                    weights[e] = max(1, min(5, int(kv.value)))
                except ValueError:
                    pass
        if weights:
            patch["people_weights"] = weights
    if patch:
        update_user_model(patch, source="conversation")
        out["profile"] = True
    bus.publish("memory.extracted", out, actor="memory", session_id=session_id)
    return out


def log_choice(chosen: str, skipped: list[str]) -> None:
    """Record which commitment the user picked over others (data to learn their weights later)."""
    init()
    db.conn().execute("CREATE TABLE IF NOT EXISTS choice_log (ts REAL, chosen TEXT, skipped TEXT)")
    db.execute("INSERT INTO choice_log VALUES (?, ?, ?)", [db.now(), chosen, json.dumps(skipped)])
