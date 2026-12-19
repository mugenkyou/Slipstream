"""Indian-name harness: script-agnostic phonetic matching of spoken names against the user's real contacts.

Why: base ASR hears "Ankit" as "and kit", writes "రాజ్‌కి" in Telugu script, or "Priya garu" as "Priya guru".
We transliterate every span to Latin, strip Telugu/Hindi case markers and honorifics, build a phonetic key,
and match against contact names/aliases. Ambiguity (two Rajs) is reported, never silently resolved."""

from __future__ import annotations

import difflib
import re
import unicodedata
from dataclasses import dataclass, field

from indic_transliteration import sanscript
from indic_transliteration.sanscript import transliterate

from . import memory

SCRIPTS = [((0x0C00, 0x0C7F), sanscript.TELUGU), ((0x0900, 0x097F), sanscript.DEVANAGARI),
           ((0x0B80, 0x0BFF), sanscript.TAMIL), ((0x0C80, 0x0CFF), sanscript.KANNADA),
           ((0x0D00, 0x0D7F), sanscript.MALAYALAM), ((0x0980, 0x09FF), sanscript.BENGALI)]
# Case markers / postpositions / honorifics glued to names in Telugu & Hindi speech ("Raj ki", "రాజ్‌కి", "Priya garu")
SUFFIXES = ["gaaru", "garu", "garu", "kiki", "kosam", "tho", "toh", "dhi", "ki", "ku", "ko", "ke", "ni", "nu", "ji",
            "ne", "se", "di", "ke", "la"]
HONORIFICS = {"garu", "gaaru", "gaaru", "ji", "sir", "madam", "anna", "akka", "bhai", "didi", "uncle", "aunty"}
WORD = re.compile(r"[\wऀ-෿‌‍]+", re.UNICODE)


def to_latin(text: str) -> str:
    out = []
    for w in text.split():
        src = next((s for (lo, hi), s in SCRIPTS if any(lo <= ord(ch) <= hi for ch in w)), None)
        out.append(transliterate(w.replace("‌", "").replace("‍", ""), src, sanscript.ITRANS) if src else w)
    return " ".join(out)


def phon(s: str) -> str:
    s = unicodedata.normalize("NFKD", to_latin(s).lower())
    s = "".join(ch for ch in s if not unicodedata.combining(ch))   # ITRANS 'è' (short e) -> e
    s = re.sub(r"[^a-z]", "", s)
    for a, b in (("aa", "a"), ("ee", "i"), ("ii", "i"), ("oo", "u"), ("uu", "u"), ("sh", "s"), ("th", "t"),
                 ("dh", "d"), ("bh", "b"), ("ph", "f"), ("kh", "k"), ("gh", "g"), ("ch", "c"), ("jh", "j"),
                 ("w", "v"), ("z", "j"), ("q", "k"), ("ck", "k"), ("x", "ks"), ("y", "i"), ("m", "n")):
        s = s.replace(a, b)
    s = re.sub(r"(.)\1+", r"\1", s)          # collapse doubles: amma -> ama
    s = re.sub(r"h", "", s)
    return s.rstrip("a") or s                 # Devanagari inherent vowel: raja ~ raj


def strip_suffix(token_latin: str) -> str:
    t = token_latin.lower()
    for suf in SUFFIXES:
        if t.endswith(suf) and len(t) - len(suf) >= 3:
            return t[: -len(suf)]
    return t


@dataclass
class NameHit:
    span: str                     # text as transcribed
    matched: str                  # alias it matched
    entity_ids: list[str]
    names: list[str]              # canonical names of all candidates
    score: float
    ambiguous: bool = False
    replacement: str | None = None


@dataclass
class NameIndex:
    keys: dict[str, set[str]] = field(default_factory=dict)   # phon key -> entity ids
    alias_of: dict[str, str] = field(default_factory=dict)    # phon key -> display alias
    canon: dict[str, str] = field(default_factory=dict)       # entity id -> canonical name

    @classmethod
    def from_memory(cls) -> "NameIndex":
        idx = cls()
        for e in memory.list_entities("person"):
            idx.canon[e["id"]] = e["canonical_name"]
            names = {e["canonical_name"], *e["aliases"], e["canonical_name"].split()[0]}
            for n in names:
                k = phon(n)
                if len(k) >= 2:
                    idx.keys.setdefault(k, set()).add(e["id"])
                    idx.alias_of.setdefault(k, n)
        return idx

    def match(self, span: str, threshold: float = 0.84) -> tuple[str, set[str], float] | None:
        latin = strip_suffix(to_latin(span))
        k = phon(latin)
        if len(k) < 2 or latin.lower() in HONORIFICS:
            return None
        if k in self.keys:
            return k, self.keys[k], 1.0
        best = max(self.keys, key=lambda x: difflib.SequenceMatcher(None, k, x).ratio(), default=None)
        if best:
            r = difflib.SequenceMatcher(None, k, best).ratio()
            if r >= threshold and abs(len(best) - len(k)) <= 2:
                return best, self.keys[best], r
        return None


COMMON = {"and", "the", "for", "to", "send", "call", "mail", "message", "pampu", "chey", "cheyi", "bhejo",
          "ki", "ko", "ke", "ku", "deck", "report", "status", "about", "with", "please", "tell", "ask", "remind", "me",
          "what", "is", "bill", "due", "today", "tomorrow", "email", "that", "this", "on", "in", "at", "my", "a"}
# everyday English words the phonetic match must never turn into a contact ("I am" -> "I Amma")
COMMON |= {"i", "am", "an", "are", "be", "do", "go", "so", "up", "us", "we", "he", "she", "it", "of", "or", "if", "no", "yes", "hi",
           "hey", "can", "you", "your", "open", "all", "one", "on", "off", "out", "now", "then", "next", "new", "own", "our", "line", "slipstream",
           "maps", "map", "move", "put", "top", "left", "right", "play", "show", "find", "make", "say", "has", "had", "was", "will", "any"}


def find_names(transcript: str, idx: NameIndex | None = None) -> tuple[str, list[NameHit]]:
    """Return (corrected_transcript, hits). Tries 1- and 2-word spans (catches 'and kit' -> 'Ankit')."""
    idx = idx or NameIndex.from_memory()
    words = WORD.findall(transcript)
    hits: list[NameHit] = []
    i = 0
    replacements: list[tuple[str, str]] = []
    while i < len(words):
        found = None
        single = idx.match(words[i]) if words[i].lower() not in COMMON else None
        if i + 1 < len(words):
            nxt = words[i + 1]
            # 1) a two-word alias said exactly ("Raj uncle") beats an ambiguous single match ("Raj")
            exact2 = idx.match(f"{words[i]} {nxt}".replace(" ", ""), threshold=1.0) if single and len(single[1]) > 1 else None
            if exact2 and len(exact2[1]) < len(single[1]):
                found = (f"{words[i]} {nxt}", exact2, 2)
            # 2) a name split by the ASR ("and kit" -> Ankit): only when neither word is a name on its own
            elif not single and nxt.lower() not in COMMON and not idx.match(nxt):
                m = idx.match(words[i] + nxt, threshold=0.88 if words[i].lower() in COMMON else 0.84)
                if m:
                    found = (f"{words[i]} {nxt}", m, 2)
        if not found and single:
            found = (words[i], single, 1)
        if found:
            span, (k, ids, score), n = found
            alias = idx.alias_of[k]
            hit = NameHit(span=span, matched=alias, entity_ids=sorted(ids), names=[idx.canon[e] for e in sorted(ids)],
                          score=round(score, 2), ambiguous=len(ids) > 1)
            # Rewrite only Latin spans that were actually misheard; native-script names are left as spoken.
            if span.isascii():
                core = strip_suffix(span.replace(" ", "")) if n == 1 else span.replace(" ", "")
                suffix = span[len(core):] if n == 1 and span.lower().startswith(core) else ""
                if core.lower() != alias.lower().replace(" ", "") and phon(core) != phon(alias) or (n == 2 and score < 1.0):
                    hit.replacement = alias + suffix
                    replacements.append((span, hit.replacement))
                elif n == 1 and core.lower() != alias.lower() and score == 1.0 and core.lower() != alias.split()[0].lower():
                    hit.replacement = alias + suffix          # spelling variant: Ankith -> Ankit
                    replacements.append((span, hit.replacement))
            hits.append(hit)
            i += n
        else:
            i += 1
    corrected = transcript
    for old, new in replacements:
        corrected = corrected.replace(old, new, 1)
    return corrected, hits
