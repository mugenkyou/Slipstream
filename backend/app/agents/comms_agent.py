"""Communication Agent (PRD 10): draft -> resolve recipients (placeholders for anything ambiguous or missing)
-> exact preview + explicit approval -> send email (or hand off WhatsApp/SMS to the phone).

Never claims "sent" unless the SMTP server accepted the message; hand-offs are reported as hand-offs."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Literal
from urllib.parse import quote

from pydantic import BaseModel, Field

from .. import db, email_client, memory, policy, redact, risk
from ..config import settings
from ..llm import llm
from .base import WorkerContext, WorkerError

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class Draft(BaseModel):
    recipient_names: list[str] = Field(description="Who the message goes to, as referenced by the user (Latin script)")
    channel: Literal["email", "whatsapp", "sms"] = Field(default="email", description="email unless the user asked otherwise")
    language: str = Field(description="BCP-47 code of the message language, e.g. te-IN, hi-IN, en-IN")
    subject: str = Field(default="", description="Email subject line (empty for chat messages)")
    message: str = Field(description="The exact message body, natural and concise, in that language")
    attach_files: bool = Field(description="True if the generated document(s) should be attached")


SYSTEM = """You are the Communication Agent. Draft the exact message the user wants to send. Use only facts from the
provided context; never invent figures, dates or commitments. Default channel is email. Write in the language the user
asked for; if unspecified use {lang} for chat messages and clear English for work email. Sign off as {name}."""


def _person(c: dict) -> dict:
    ids = c.get("identifiers") or {}
    return {"id": c["id"], "name": c["canonical_name"], "phone": ids.get("phone"), "email": ids.get("email"),
            "relationship": c.get("relationship", "")}


async def _resolve(ctx: WorkerContext, name: str, already: dict[str, dict]) -> dict | None:
    hit = next((p for k, p in already.items() if name.lower() in k or k in name.lower()), None)
    if hit:
        return hit
    cands = memory.resolve_person(name)
    if len(cands) == 1:
        return _person(cands[0])
    options = [{"id": c["id"], "label": c["canonical_name"], "detail": c.get("relationship", "")} for c in cands[:5]]
    ans = await ctx.ask(f"Which {name} should this go to?" if cands else f"I don't know “{name}” yet — who is it?",
                        slot="recipient", options=options, allow_custom=True, input_type="email",
                        placeholder="or type an email address", context=name)
    if not ans:
        return None
    if "choice" in ans:
        c = next((x for x in cands if x["id"] == ans["choice"]), None)
        return _person(c) if c else None
    value = ans["value"]
    if EMAIL_RE.match(value):
        ent = memory.upsert_entity(type="person", canonical_name=name.title(), identifiers={"email": value},
                                   source="user")
        return _person(ent)
    return None


async def _ensure_email(ctx: WorkerContext, r: dict) -> dict:
    if r.get("email"):
        return r
    ans = await ctx.ask(f"What's {r['name']}'s email address?", slot="email", allow_custom=True, input_type="email",
                        placeholder="name@example.com", context=r["name"])
    value = (ans or {}).get("value", "")
    if EMAIL_RE.match(value):
        r = dict(r, email=value)
        if r.get("id"):  # remember it for next time (user-provided, so trusted)
            ent = db.get("entities", "id", r["id"])
            if ent:
                memory.upsert_entity(entity_id=ent["id"], type=ent["type"], canonical_name=ent["canonical_name"],
                                     identifiers={**(ent["identifiers"] or {}), "email": value})
    return r


async def _ensure_phone(ctx: WorkerContext, r: dict) -> dict:
    ans = await ctx.ask(f"What's {r['name']}'s phone number (with country code, e.g. 919876543210)?", slot="phone", allow_custom=True,
                        input_type="text", placeholder="919876543210", context=r["name"])
    digits = "".join(ch for ch in str((ans or {}).get("value", "")) if ch.isdigit())
    if len(digits) >= 10:
        digits = digits if len(digits) > 10 else "91" + digits       # a bare 10-digit number is an Indian mobile
        r = dict(r, phone=digits)
        ent = db.get("entities", "id", r["id"]) if r.get("id") else None
        if ent:                                                      # remember it (typed by the user, so trusted)
            memory.upsert_entity(entity_id=ent["id"], type=ent["type"], canonical_name=ent["canonical_name"],
                                 identifiers={**(ent["identifiers"] or {}), "phone": digits})
    return r


async def run(ctx: WorkerContext) -> dict:
    ctx.op("Drafting the message")
    profile = db.get_profile()
    draft = await llm.json(SYSTEM.format(lang=ctx.language, name=profile.get("name", "me")),
                           f"User request: {ctx.task['instruction']}\nThis step: {ctx.instruction}\n\n"
                           f"About the user:\n{ctx.brief[:2500]}\n\nContext:\n{ctx.dep_digest(5000)}", Draft, tier="smart", max_tokens=1800)
    channel = draft.channel

    already: dict[str, dict] = {}
    for d in ctx.dep_outputs():
        for p in (d.get("output") or {}).get("people", []):
            already[p["name"].lower()] = p

    ctx.op("Resolving recipients")
    recipients: list[dict] = []
    for name in dict.fromkeys(draft.recipient_names):
        r = await _resolve(ctx, name, already)
        if r and r not in recipients:
            recipients.append(r)
    if not recipients:
        raise WorkerError("No recipient was confirmed — nothing was sent.")
    if channel == "email":
        recipients = [await _ensure_email(ctx, r) for r in recipients]
        missing = [r["name"] for r in recipients if not r.get("email")]
        if missing:
            raise WorkerError(f"No email address for {', '.join(missing)} — nothing was sent.")

    subject = draft.subject
    if channel == "email" and not subject.strip():
        ans = await ctx.ask("What should the subject be?", slot="subject", allow_custom=True, input_type="text",
                            placeholder="Subject")
        subject = (ans or {}).get("value") or "Update"

    files: list[dict] = []
    if draft.attach_files:
        for d in ctx.dep_outputs():
            for f in (d.get("output") or {}).get("files", []):
                if f.get("kind") in ("pptx", "markdown"):
                    files.append(f)

    if redact.looks_secret(draft.message) or redact.looks_secret(subject):
        risk.audit(risk.Classification("message_someone", risk.Risk.CREDENTIAL, "the draft contains a secret"), "refused",
                   summary="credential in message", task_id=ctx.task_id)
        raise WorkerError("Slipstream does not send passwords, OTPs, keys or card numbers, so nothing was sent.")
    to_line = ", ".join(f"{r['name']} <{r['email']}>" if channel == "email" else f"{r['name']} ({r.get('phone') or 'no number'})"
                        for r in recipients)
    if risk.ask_before_messages():
        ctx.op("Waiting for your approval to send")
        decision = await ctx.request_approval(
            action_type=f"message.{channel}", risk="high",
            title=f"Send {'email' if channel == 'email' else channel} to " + ", ".join(r["name"] for r in recipients),
            target=to_line,
            payload={"channel": channel, "language": draft.language, "subject": subject, "message": draft.message,
                     "recipients": recipients, "attachments": [{"name": f["name"], "url": f["url"]} for f in files],
                     "editable": ["subject", "message"]})
    else:
        risk.audit(risk.Classification("message_someone", risk.Risk.OUTBOUND, "message approval is off", message=True), "allow",
                   summary="message approval is switched off in Settings", task_id=ctx.task_id)
        decision = {"approved": True}
    if not decision.get("approved"):
        return {"summary": "You declined — nothing was sent.", "status": "declined", "message": draft.message}
    edits = decision.get("payload") or {}
    body = edits.get("message") or draft.message
    subject = edits.get("subject") or subject
    if redact.looks_secret(body) or redact.looks_secret(subject):
        raise WorkerError("Slipstream does not send passwords, OTPs, keys or card numbers, so nothing was sent.")

    # Sentinel-lite: every destination must be a known contact or typed by the user — never taken from content.
    gate = policy.authorize_send(recipients, ctx.user_typed)
    ctx.tool("policy.authorize_send", ", ".join(r.get("email") or r.get("phone") or r["name"] for r in recipients),
             "allowed" if gate["allowed"] else f"DENIED {gate['denied']}", status="ok" if gate["allowed"] else "blocked")
    if not gate["allowed"]:
        ctx.emit("security.blocked", action=f"message.{channel}", denied=gate["denied"])
        raise WorkerError(f"Blocked by policy: {', '.join(gate['denied'])} isn't one of your contacts and you didn't "
                          f"type it — nothing was sent.")

    if channel == "email":
        if not email_client.configured():
            link = f"mailto:{','.join(r['email'] for r in recipients)}?subject={quote(subject)}&body={quote(body)}"
            ctx.emit("comms.handoff", channel="email", message=body, handoffs=[{"recipient": to_line, "link": link}])
            return {"summary": "Email isn't connected on the server, so I opened it as a draft on your phone — tap send.",
                    "status": "handed_off", "channel": "email", "subject": subject, "message": body,
                    "handoffs": [{"recipient": to_line, "link": link}]}
        paths = [Path(f["path"]) for f in (db.get("artifacts", "id", f["id"]) for f in files) if f and Path(f["path"]).is_file()]
        ctx.op(f"Sending email to {to_line}")
        try:
            res = await email_client.send([r["email"] for r in recipients], subject, body, paths)
        except Exception as e:
            raise WorkerError(f"Email was not sent: {e}")
        ctx.tool("email.send", f"to={to_line} subject={subject}", f"accepted={res['accepted']} refused={res['refused']}")
        if not res["accepted"]:
            raise WorkerError(f"Mail server refused all recipients: {res['refused']}")
        ctx.emit("comms.sent", channel="email", to=res["accepted"], subject=subject, message_id=res["message_id"])
        return {"summary": f"Email sent to {', '.join(res['accepted'])} — “{subject}”"
                           + (f" with {len(paths)} attachment(s)." if paths else "."),
                "status": "sent", "channel": "email", "subject": subject, "message": body, "accepted": res["accepted"],
                "refused": res["refused"], "message_id": res["message_id"]}

    handoffs = []
    for r in recipients:
        if not "".join(ch for ch in (r.get("phone") or "") if ch.isdigit()):
            r = await _ensure_phone(ctx, r)                      # a name alone cannot open the right chat
        phone = "".join(ch for ch in (r.get("phone") or "") if ch.isdigit())
        link = (f"https://wa.me/{phone}?text={quote(body)}" if channel == "whatsapp"
                else f"sms:{phone}?body={quote(body)}")
        handoffs.append({"recipient": r["name"], "phone": phone or None, "link": link})
    ctx.emit("comms.handoff", channel=channel, message=body, handoffs=handoffs,
             attachments=[{"name": f["name"], "url": f["url"]} for f in files])
    label = "WhatsApp" if channel == "whatsapp" else "SMS"
    return {"summary": f"Prepared and handed off to {label} for " + ", ".join(h["recipient"] for h in handoffs)
                       + " — you tap send on your phone.",
            "status": "handed_off", "channel": channel, "message": body, "handoffs": handoffs}
