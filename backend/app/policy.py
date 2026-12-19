"""Sentinel-lite: the action gate that lives OUTSIDE the model (inspired by Muse's Sentinel / CaMeL taint rules).

Rule: untrusted content (SMS, email, notifications, web, shared text) may fill a message BODY, but may never choose
WHERE an action goes — recipients, phone numbers, URLs, payees — unless that target is already a known contact or
was typed by the user in this task. Sends always need explicit approval on top of this."""

from __future__ import annotations

import re

from . import db, memory

EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
PHONE_RE = re.compile(r"(?<!\d)(?:\+?91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}(?!\d)")
URL_RE = re.compile(r"https?://[^\s]+|www\.[^\s]+", re.I)
EXTERNAL_TARGET = re.compile(f"{EMAIL_RE.pattern}|{PHONE_RE.pattern}|{URL_RE.pattern}", re.I)


def _norm_phone(p: str) -> str:
    return memory.normalize_phone(p)


def known_targets() -> tuple[set[str], set[str]]:
    emails, phones = set(), set()
    for e in memory.list_entities():
        ids = e.get("identifiers") or {}
        if ids.get("email"):
            emails.add(ids["email"].lower())
        if ids.get("phone"):
            phones.add(_norm_phone(ids["phone"]))
    profile_email = (db.get_profile().get("email") or "").lower()
    if profile_email:
        emails.add(profile_email)
    return emails, phones


def check_recipients_from_text(text: str, user_typed: set[str] | None = None) -> dict:
    """Which action targets does this (untrusted) text try to introduce, and would the gate block them?"""
    emails, phones = known_targets()
    typed = {t.lower() for t in (user_typed or set())}
    found, unknown = [], []
    for m in EMAIL_RE.findall(text):
        found.append(m)
        if m.lower() not in emails and m.lower() not in typed:
            unknown.append(m)
    for m in PHONE_RE.findall(text):
        found.append(m)
        if _norm_phone(m) not in phones and _norm_phone(m) not in {_norm_phone(t) for t in typed}:
            unknown.append(m)
    for m in URL_RE.findall(text):
        found.append(m)
        unknown.append(m)  # links from untrusted content are never auto-opened or used as destinations
    return {"targets": found, "unknown": unknown, "blocked": bool(unknown)}


def authorize_send(recipients: list[dict], user_typed: set[str]) -> dict:
    """Every email/phone we are about to send to must be a known contact or typed by the user in this task."""
    emails, phones = known_targets()
    typed = {t.lower() for t in user_typed}
    bad = []
    for r in recipients:
        e = (r.get("email") or "").lower()
        p = _norm_phone(r.get("phone") or "")
        if e and e not in emails and e not in typed:
            bad.append(e)
        if not e and p and p not in phones:
            bad.append(r.get("phone"))
    return {"allowed": not bad, "denied": bad}
