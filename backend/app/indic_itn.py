"""Inverse text normalisation for code-mixed Indian speech: money, numbers, dates and times.

ASR gives "Raj uncle ki padi hazaar ellundi pampu" — an app needs ₹10,000 and a concrete date. Handles Telugu and
Hindi (Latin or native script), English, Indian grouping (lakh/crore), fractional idioms (dedh, dhai, sava, saadhe),
and flags genuinely ambiguous words ("kal" = yesterday OR tomorrow) instead of guessing."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone

from .names import phon, to_latin

IST = timezone(timedelta(hours=5, minutes=30))

# value words (keys normalised with phon so Telugu/Devanagari/Latin spellings collapse)
_UNITS = {
    # English
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
    "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16,
    "seventeen": 17, "eighteen": 18, "nineteen": 19, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50,
    "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90,
    # Hindi
    "ek": 1, "do": 2, "teen": 3, "tin": 3, "char": 4, "chaar": 4, "paanch": 5, "panch": 5, "chhe": 6, "chhah": 6,
    "saat": 7, "aath": 8, "nau": 9, "das": 10, "gyarah": 11, "barah": 12, "terah": 13, "chaudah": 14, "pandrah": 15,
    "solah": 16, "satrah": 17, "atharah": 18, "unnis": 19, "bees": 20, "bis": 20, "pachees": 25, "pachchis": 25,
    "tees": 30, "chalees": 40, "chalis": 40, "pachaas": 50, "pachas": 50, "sattar": 70, "assi": 80,
    "nabbe": 90,
    # Telugu
    "okati": 1, "oka": 1, "okka": 1, "rendu": 2, "moodu": 3, "mudu": 3, "naalugu": 4, "nalugu": 4, "aidu": 5,
    "ayidu": 5, "aaru": 6, "edu": 7, "eedu": 7, "enimidi": 8, "tommidi": 9, "padi": 10, "padakondu": 11,
    "pannendu": 12, "padihenu": 15, "iravai": 20, "iruvai": 20, "muppai": 30, "nalabhai": 40, "nalabai": 40,
    "yabhai": 50, "yabai": 50, "aravai": 60, "debbhai": 70, "debbai": 70, "enabhai": 80, "enabai": 80,
    "tombhai": 90, "tombai": 90,
}
_MULT = {
    "hundred": 100, "sau": 100, "so": 100, "vanda": 100, "vandalu": 100, "nooru": 100, "vandala": 100,
    "thousand": 1000, "hazaar": 1000, "hazar": 1000, "hajar": 1000, "veyyi": 1000, "vela": 1000, "velu": 1000,
    "lakh": 100_000, "lakhs": 100_000, "lac": 100_000, "laksha": 100_000, "lakshalu": 100_000,
    "lakshala": 100_000, "crore": 10_000_000, "crores": 10_000_000, "karod": 10_000_000, "koti": 10_000_000,
    "kotlu": 10_000_000,
}
_FRACT = {"dedh": 1.5, "dhai": 2.5, "adhai": 2.5, "sava": 1.25, "pauna": 0.75, "aragh": 0.5, "ara": 0.5}
_SAADHE = {"saadhe", "sadhe", "sade"}  # "saadhe teen hazaar" = 3,500
_CURRENCY = {"rs", "rupees", "rupee", "rupaye", "rupay", "rupaya", "rupayalu", "rupaayalu", "rupaylu", "inr", "bucks",
             "rupayala", "taka"}
_PAY_VERBS = {"pay", "send", "transfer", "pampu", "pampinchu", "bhejo", "bhej", "kattu", "kattali", "due", "bill",
              "rent", "emi", "debit", "credited", "debited", "owe", "ivvu", "ivvali", "dena", "dene", "kharcha"}

UNITS = {phon(k): v for k, v in _UNITS.items()}
MULT = {phon(k): v for k, v in _MULT.items()}
FRACT = {phon(k): v for k, v in _FRACT.items()}
SAADHE = {phon(k) for k in _SAADHE}
CURRENCY = {phon(k) for k in _CURRENCY}
PAY = {phon(k) for k in _PAY_VERBS}
# money context by stem on the raw Latin text (bhejna, bheje, pampinchu, kattali, transferred, ...)
PAY_STEMS = ("pay", "send", "sent", "transfer", "pamp", "bhej", "katt", "ivv", "dena", "dedo", "owe", "rent", "bill",
             "emi", "due", "debit", "credit", "kharch", "fees", "price", "cost", "lend", "borrow", "udhaar", "advance")
# Short number words that are also ordinary words ("do", "at"~aath, "so", "one"): only numbers next to a
# multiplier, currency or another number word.
WEAK = {phon(k) for k in ("do", "ek", "so", "oka", "okka", "ara", "aragh", "char", "nau", "das", "tin", "teen", "bis",
                          "edu", "aaru", "saat", "aath", "one", "ten", "nine", "six")}
ORDINAL = {"st", "nd", "rd", "th"}
FUTURE_RE = re.compile(r"\b(\w+(unga|ungi|enge|oge|ega|egi|na hai|ali|aali|tanu|tha nu|stanu)|bhejna|karna|kar dena|"
                       r"karo|pampu|pampinchu|remind|cheyyi|chey|will|plan|meeting|call)\b")
PAST_RE = re.compile(r"\b(tha|thi|the|kiya|kiye|gaya|gayi|ayyindi|chesanu|chesa|vachindi|hua|hui|did|was|were|sent|bheje)\b")

_DAY_WORDS = {
    0: ["today", "aaj", "ivvala", "ivala", "eeroju", "iroju", "ee roju", "aaj hi", "tonight", "ee raatri"],
    1: ["tomorrow", "repu", "kal subah"],
    2: ["day after tomorrow", "ellundi", "ellundhi"],
    -1: ["yesterday", "ninna", "monna"],
}
_AMBIGUOUS_DAY = {"kal": (-1, 1), "parson": (-2, 2), "parso": (-2, 2)}
_WEEKDAYS = {
    0: ["monday", "somvar", "somvaar", "somavaram", "somavaaram"],
    1: ["tuesday", "mangalvar", "mangalvaar", "mangalavaram"],
    2: ["wednesday", "budhvar", "budhvaar", "budhavaram"],
    3: ["thursday", "guruvar", "guruvaar", "guruvaram", "brihaspativar", "lakshmivaram"],
    4: ["friday", "shukravar", "shukravaar", "sukravaram", "shukravaram"],
    5: ["saturday", "shanivar", "shanivaar", "shanivaram", "sanivaram"],
    6: ["sunday", "ravivar", "itvaar", "itwar", "aadivaram", "adivaram"],
}
_NEXT = {"next", "agle", "agla", "aglaa", "vachhe", "vache", "vachchey", "raabooye", "coming", "upcoming"}
_PERIOD = {"morning": 9, "subah": 9, "udayam": 9, "poddunna": 9, "afternoon": 14, "dopahar": 14, "madhyahnam": 14,
           "evening": 18, "shaam": 18, "sham": 18, "saayantram": 18, "sayantram": 18, "night": 21, "raat": 21,
           "raatri": 21, "ratri": 21}
_MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}

DAY = {phon(w): d for d, ws in _DAY_WORDS.items() for w in ws if " " not in w}
AMBIG = {phon(k): v for k, v in _AMBIGUOUS_DAY.items()}
WEEK = {phon(w): d for d, ws in _WEEKDAYS.items() for w in ws}
NEXT = {phon(w) for w in _NEXT}
PERIOD = {phon(k): v for k, v in _PERIOD.items()}

TOKEN = re.compile(r"₹|[ऀ-෿‌‍]+|[\d][\d,]*(?:\.\d+)?k?|[^\W\d_]+", re.UNICODE)


@dataclass
class Entity:
    kind: str                 # amount | number | date | time
    span: str
    value: object
    display: str
    ambiguous: bool = False
    options: list = field(default_factory=list)
    note: str = ""


def _num_from_digits(tok: str) -> float | None:
    t = tok.lower().replace(",", "")
    mult = 1000 if t.endswith("k") else 1
    t = t.rstrip("k")
    try:
        return float(t) * mult
    except ValueError:
        return None


def _inr(v: float) -> str:
    """Indian digit grouping: 150000 -> ₹1,50,000"""
    neg, v = v < 0, abs(v)
    whole = int(round(v))
    s = str(whole)
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        head = re.sub(r"(\d)(?=(\d\d)+$)", r"\1,", head)
        s = head + "," + tail
    frac = "" if abs(v - whole) < 1e-9 else f"{v - int(v):.2f}"[1:]
    return ("-" if neg else "") + "₹" + s + frac


def parse(text: str, today: date | None = None) -> list[Entity]:
    today = today or datetime.now(IST).date()
    raw = TOKEN.findall(text)
    toks = [(t, phon(to_latin(t)) if not t[0].isdigit() and t != "₹" else t.lower()) for t in raw]
    ents: list[Entity] = []
    i = 0
    latin_text = to_latin(text).lower()
    while i < len(toks):
        word, key = toks[i]
        nxt_raw = toks[i + 1][0].lower() if i + 1 < len(toks) else ""
        # ---- dates written with digits: "25 nov", "1st" ---------------------------------------
        if word.isdigit() and nxt_raw[:3] in _MONTHS and 1 <= int(word) <= 31:
            d = date(today.year, _MONTHS[nxt_raw[:3]], int(word))
            if d < today:
                d = d.replace(year=today.year + 1)
            ents.append(Entity("date", f"{word} {toks[i + 1][0]}", d.isoformat(), d.strftime("%a %d %b")))
            i += 2
            continue
        if word.isdigit() and nxt_raw in ORDINAL and 1 <= int(word) <= 31:
            dom = int(word)
            y, m = today.year, today.month
            if dom < today.day:
                y, m = (y + 1, 1) if m == 12 else (y, m + 1)
            try:
                d = date(y, m, dom)
                ents.append(Entity("date", word + nxt_raw, d.isoformat(), d.strftime("%a %d %b"),
                                   note="day of month"))
            except ValueError:
                pass
            i += 2
            continue
        # ---- numbers / money -------------------------------------------------------
        if word == "₹" or word[0].isdigit() or key in UNITS or key in MULT or key in FRACT or key in SAADHE:
            j, total, cur, frac, saadhe, used, cur_mark = i, 0.0, 0.0, None, False, [], False
            while j < len(toks):
                w, k = toks[j]
                if w == "₹":
                    cur_mark = True
                elif w[0].isdigit():
                    n = _num_from_digits(w)
                    if n is None or (cur and n >= 1 and not used[-1:] == ["₹"]):
                        break
                    cur += n
                elif k in SAADHE:
                    saadhe = True
                elif k in FRACT:
                    frac = FRACT[k]
                elif k in UNITS:
                    if cur and UNITS[k] >= 10 and cur % 10 == 0 and cur < 100 and False:
                        break
                    cur += UNITS[k]
                elif k in MULT:
                    base = frac if frac is not None else (cur + 0.5 if saadhe else cur) or 1
                    frac, saadhe = None, False
                    val = base * MULT[k]
                    if MULT[k] >= 1000:
                        total += val
                        cur = 0
                    else:
                        cur = val
                elif k in CURRENCY:
                    cur_mark = True
                    used.append(w)
                    j += 1
                    break
                else:
                    break
                used.append(w)
                j += 1
            value = total + cur + (frac or 0)
            word_keys = [phon(to_latin(u)) for u in used if not u[0].isdigit() and u != "₹"]
            only_weak = (bool(word_keys) and all(k in WEAK for k in word_keys) and len(word_keys) == 1
                         and not any(u[0].isdigit() for u in used) and not cur_mark)
            if used and value and not only_weak:
                window = " ".join(t for t, _ in toks[max(0, i - 4): j + 4]).lower()
                window = to_latin(window).lower()
                is_money = (cur_mark or bool({k for _, k in toks[max(0, i - 4): j + 3]} & CURRENCY)
                            or any(re.search(r"\b" + s, window) for s in PAY_STEMS))
                span = " ".join(used)
                ents.append(Entity("amount" if is_money else "number", span, value,
                                   _inr(value) if is_money else _inr(value).lstrip("₹")))
                i = j
                continue
        # ---- dates ---------------------------------------------------------------------
        if key in DAY:
            d = today + timedelta(days=DAY[key])
            ents.append(Entity("date", word, d.isoformat(), d.strftime("%a %d %b")))
        elif key in AMBIG:
            past, fut = AMBIG[key]
            opts = [(today + timedelta(days=past)).isoformat(), (today + timedelta(days=fut)).isoformat()]
            # tense cues: future verbs/plans -> tomorrow; past markers -> yesterday
            ctx = to_latin(" ".join(t for t, _ in toks[i: i + 8])).lower()
            future = FUTURE_RE.search(ctx)
            past_cue = PAST_RE.search(ctx)
            if future and not past_cue:
                d = date.fromisoformat(opts[1]); ents.append(Entity("date", word, d.isoformat(), d.strftime("%a %d %b"),
                                                                     note="'kal' read as tomorrow from the verb tense"))
            elif past_cue and not future:
                d = date.fromisoformat(opts[0]); ents.append(Entity("date", word, d.isoformat(), d.strftime("%a %d %b"),
                                                                     note="'kal' read as yesterday from the verb tense"))
            else:
                ents.append(Entity("date", word, None, "yesterday or tomorrow?", ambiguous=True, options=opts))
        elif key in WEEK:
            prev = toks[i - 1][1] if i else ""
            delta = (WEEK[key] - today.weekday()) % 7 or 7
            if prev in NEXT and delta < 7 and WEEK[key] <= today.weekday():
                pass
            elif prev in NEXT and WEEK[key] > today.weekday():
                delta += 7 if "next" in toks[i - 1][0].lower() else 0
            d = today + timedelta(days=delta)
            span = (toks[i - 1][0] + " " + word) if prev in NEXT else word
            ents.append(Entity("date", span, d.isoformat(), d.strftime("%a %d %b")))
        elif key in PERIOD:
            ents.append(Entity("time", word, PERIOD[key], f"{PERIOD[key]:02d}:00 ({word})"))
        i += 1
    # clock times: "6 pm", "6 baje", "saayantram 6 ki" -> one time entity (period word sets am/pm)
    clocks = []
    for m in re.finditer(r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm|baje|ki|gantalaku|o'clock)\b", latin_text):
        h = int(m.group(1)) % 24
        period = next((e for e in ents if e.kind == "time"), None)
        if (m.group(3) == "pm" or (period and period.value >= 14)) and h < 12:
            h += 12
        clocks.append(Entity("time", m.group(0), h, f"{h:02d}:{m.group(2) or '00'}"))
    if clocks:
        ents = [e for e in ents if e.kind != "time"] + clocks
        clock_nums = {c.span.split()[0].split(":")[0] for c in clocks}
        ents = [e for e in ents if not (e.kind == "number" and e.span in clock_nums)]
    return ents


def annotate(text: str, today: date | None = None) -> dict:
    ents = parse(text, today)
    return {"text": text, "entities": [e.__dict__ for e in ents],
            "needs_clarification": [e.__dict__ for e in ents if e.ambiguous]}
