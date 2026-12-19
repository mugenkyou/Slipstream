"""Spoken number words to digits, before the model sees the text. A thin layer over indic_itn, the project's one place that
understands Telugu and Hindi numbers, money and idioms (aidu vandalu = 500, dedh sau = 150, dhai hazaar = 2500, sava do sau = 125).

Sarvam's recognizer already writes most spoken amounts as digits ("₹500", "2,500", "3,00,000"). This catches what it does not:
typed text, romanised words, half-heard phrases. The model is shown the digits with the original words kept beside them, for
example "aidu vandalu rupayalu" becomes "₹500 (aidu vandalu rupayalu)". Only money, or a number of 100 or more, is rewritten, so
ordinary words ("ek baat", "padi") and text that is already digits are never touched."""

from __future__ import annotations

import re

from . import indic_itn


def normalize(text: str) -> str:
    if not text:
        return text
    try:
        entities = indic_itn.annotate(text)["entities"]
    except Exception:
        return text                                            # never let this helper break a request
    out = text
    for e in entities:
        kind, value, span = e.get("kind"), e.get("value"), (e.get("span") or "").strip()
        if kind not in ("amount", "number") or e.get("ambiguous") or not span or not isinstance(value, (int, float)):
            continue
        if re.search(r"\d", span) or span not in out:          # already digits, or not found verbatim
            continue
        if kind != "amount" and value < 100:                   # a lone small number word is just a word
            continue
        digits = f"{int(value)}" if float(value).is_integer() else f"{value:g}"
        out = out.replace(span, f"{'₹' if kind == 'amount' else ''}{digits} ({span})", 1)
    return out
