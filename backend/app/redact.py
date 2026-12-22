"""Hide secrets before text reaches a model, a log, a trace event or an audit record.

Walks dicts, lists and JSON; covers headers, URLs and env assignments. OTP and PIN rules are narrow (Indian postal
PIN codes and "security deposit of 25000" are not secrets), and reads this app's saved keys as well as the environment.

Never apply this to the arguments a tool executes with: only to what is shown, logged or sent to a model.
Pattern based, so an unusual secret format can slip through; the list of our own key values covers ours."""
from __future__ import annotations

import json
import logging
import os
import re
import traceback
from typing import Any

HIDDEN = "[hidden]"
_VALUE = r"""(?!\[hidden\])[^\s"',;{}\[\]<>&]+"""
_PATTERNS = [
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|$)", re.S),
    re.compile(r"(?<![\w-])(?:sk|rk|pk)[-_][A-Za-z0-9_-]{16,}"),            # OpenAI, OpenRouter, Stripe, Sarvam
    re.compile(r"\b(?:nvapi-|gsk_|tvly-)[A-Za-z0-9_-]{16,}"),
    re.compile(r"\b(?:ghp|gho|ghu|ghs|github_pat)_[A-Za-z0-9_]{20,}"),
    re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
    re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b"),
    re.compile(r"\bAQ\.[0-9A-Za-z_-]{30,}"),                               # Google, the newer kind
    re.compile(r"\bxox[abpr]-[A-Za-z0-9-]{10,}"),
    re.compile(r"\b\d{8,10}:AA[A-Za-z0-9_-]{30,}"),                         # Telegram bot token
    re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}"),     # JWT
]
_PREFIXED = [       # (keep group 1, hide the rest)
    re.compile(r"(?i)(\bbearer\s+)(?!\[hidden\])[A-Za-z0-9._~+/=-]{12,}"),
    re.compile(rf"(?i)(\b(?:authorization|x-equal-token|x-api-key|set-cookie|cookie)\s*[:=]\s*(?:(?:bearer|basic|token)\s+)?)"
               rf"(?!bearer\b|basic\b){_VALUE}"),
    re.compile(rf"(?i)([?&](?:token|key|api_key|apikey|access_token|secret|sig|password)=){_VALUE}"),
    re.compile(rf"(\b[A-Z0-9_]*(?:API_KEY|TOKEN|SECRET|PASSWORD)\s*=\s*[\"']?){_VALUE}"),
]
_LABELLED = re.compile(
    r"(?i)\b(password|passcode|passwd|pwd|cvv|cvc|secret|api[ _-]?key|access[ _-]?token|auth[ _-]?token|"
    r"(?:upi|atm|card)[ _-]?pin|pin(?![ _-]?code))(\s*(?:\bis\b|:|=)\s*|\s+-\s+)(" + _VALUE + ")")
_NOT_SECRET = {"required", "incorrect", "wrong", "invalid", "reset", "expired", "protected", "not", "the", "a", "an",
               "changed", "missing", "set", "empty", "none", "null", "true", "false", "mandatory", "needed"}
_OTP = re.compile(
    r"(?i)\b((?:otp|one[- ]time(?:[- ]?(?:password|code|pin))?|(?:verification|security|login|sign[- ]?in|auth\w*|"
    r"confirmation)[ -]?(?:code|pin|otp))\b[^.\n\d]{0,40}?)(?<!\d)\d{4,8}(?!\d)")
_OTP_FIRST = re.compile(r"(?i)(?<!\d)\d{4,8}(?=\s+is\s+(?:your|the)\s+[^.\n\d]{0,30}?\b(?:otp|one[- ]time|verification code)\b)")
_CARD = re.compile(r"(?<!\d)(?:\d[ -]?){12,18}\d(?!\d)")
_SECRET_KEY = re.compile(r"(?i)(?:password|passwd|passcode|secret|api[_-]?key|token|authorization|cookie)$"
                         r"|(?:^|[_-])(?:pwd|pin|otp|cvv|cvc)$")
_SECRET_NAME = re.compile(r"(?i)key|token|password|secret|_ics")


def _own_values() -> list[str]:
    """The exact values of this PC's own secrets: environment variables and keys saved from the app."""
    from .config import settings
    found = {v.strip() for k, v in os.environ.items() if _SECRET_NAME.search(k)}
    found |= {v.strip() for k in dir(settings) if _SECRET_NAME.search(k)
              if isinstance(v := getattr(settings, k, None), str)}
    return sorted((v for v in found if len(v) >= 8), key=len, reverse=True)


def _luhn(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch) * (2 if i % 2 else 1)
        total += d - 9 if d > 9 else d
    return total % 10 == 0 and any(c != "0" for c in digits)


def _text(text: str) -> str:
    for value in _own_values():
        text = text.replace(value, HIDDEN)
    for pattern in _PATTERNS:
        text = pattern.sub(HIDDEN, text)
    for pattern in _PREFIXED:
        text = pattern.sub(lambda m: m.group(1) + HIDDEN, text)

    def labelled(m: re.Match) -> str:
        label, value = m.group(1).lower(), m.group(3).rstrip(".!?")
        if value.lower() in _NOT_SECRET:
            return m.group(0)
        if label == "pin" and re.fullmatch(r"\d{6}", value):          # an Indian postal PIN, not a bank PIN
            return m.group(0)
        return m.group(1) + m.group(2) + HIDDEN

    text = _LABELLED.sub(labelled, text)
    text = _OTP.sub(lambda m: m.group(1) + HIDDEN, text)
    text = _OTP_FIRST.sub(HIDDEN, text)

    def card(m: re.Match) -> str:
        digits = re.sub(r"\D", "", m.group(0))
        return HIDDEN if 13 <= len(digits) <= 19 and _luhn(digits) else m.group(0)

    return _CARD.sub(card, text)


def redact(value: Any) -> Any:
    """A redacted copy of a string, dict or list. The input is never changed."""
    if isinstance(value, str):
        if value[:1] in ("{", "["):
            try:
                parsed = json.loads(value)
            except ValueError:
                pass
            else:
                clean = redact(parsed)
                return value if clean == parsed else json.dumps(clean, ensure_ascii=False)
        return _text(value) if value else value
    if isinstance(value, dict):
        return {k: (HIDDEN if _SECRET_KEY.search(str(k)) and isinstance(v, (str, int)) and not isinstance(v, bool)
                    and v != "" else redact(v)) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact(v) for v in value]
    return value


def looks_secret(value: Any) -> bool:
    clean = redact(value)
    return clean != (list(value) if isinstance(value, tuple) else value)


def install_log_redaction() -> None:
    """Every log record from every logger, including tracebacks, is redacted when it is created."""
    previous = logging.getLogRecordFactory()
    if getattr(previous, "_redacts", False):
        return

    def factory(*args, **kwargs):
        record = previous(*args, **kwargs)
        try:
            if isinstance(record.args, tuple):              # argument by argument: uvicorn's access log unpacks them
                record.args = tuple(_text(a) if isinstance(a, str) else a for a in record.args)
            message = record.getMessage()
            clean = _text(message)
            if clean != message:
                record.msg, record.args = clean, ()
            if record.exc_info and record.exc_info[0]:
                record.exc_text = _text("".join(traceback.format_exception(*record.exc_info)).rstrip())
        except Exception:                                   # a bad format string must still reach the normal handler
            pass
        return record

    factory._redacts = True
    logging.setLogRecordFactory(factory)
