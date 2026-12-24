"""Language lock: the languages this user actually speaks, enforced in code.

Auto language detection on short, code-mixed Indian speech drifts to look-alike languages (Telugu heard as
Malayalam/Kannada/Tamil, Hindi as Marathi). Nothing downstream should trust a detected language that is outside the
set the user speaks:

  allowed()   the user's languages, in priority order (env VOICE_LANGUAGES, default Telugu, Hindi, English)
  primary()   the first one: used to re-read audio that drifted, and as the reply language when unsure
  conform()   map a detected language to an allowed one, and say whether it had to be corrected
  prompt()    one sentence for model prompts: reply only in these languages, never switch mid-sentence
"""

from __future__ import annotations

import re

from .config import settings

NAMES = {"te-IN": "Telugu", "hi-IN": "Hindi", "en-IN": "English", "ta-IN": "Tamil", "kn-IN": "Kannada",
         "ml-IN": "Malayalam", "mr-IN": "Marathi", "bn-IN": "Bengali", "gu-IN": "Gujarati", "pa-IN": "Punjabi",
         "od-IN": "Odia"}
MIN_CONFIDENCE = 0.55          # below this, a detection that is not clearly one of the user's languages is re-read


def only_english() -> bool:
    """The user chose English: speech is written down as English, and answers are in English, whatever language is used."""
    from . import ui_prefs
    return ui_prefs.get()["language"] == "en"


def allowed() -> list[str]:
    if only_english():
        return ["en-IN"]
    langs = [x for x in (settings.voice_languages or []) if x]
    return langs or ["en-IN"]


def primary() -> str:
    return allowed()[0]


def clamp(code: str | None) -> str:
    """A language code forced into the allowed set: an Indian language the user does not speak becomes the primary one
    (Marathi or Hindi -> Telugu when only Telugu and English are allowed); anything else becomes English if allowed."""
    ok = allowed()
    if code in ok:
        return code
    if code and code != "en-IN" and code not in ("unknown", "auto"):
        return primary()
    return "en-IN" if "en-IN" in ok else primary()


def conform(detected: str | None, probability: float | None = None) -> tuple[str, bool]:
    """(language, corrected). A detection inside the allowed set is kept (unless it is a low-confidence guess for a
    language we would not expect); anything else becomes the primary language."""
    ok = allowed()
    if detected and detected in ok:
        return detected, False
    if detected == "mr-IN" and "hi-IN" in ok:          # Marathi and Hindi share a script; the user speaks Hindi
        return "hi-IN", True
    return primary(), bool(detected and detected not in ("unknown", "auto"))


def needs_reread(detected: str | None, probability: float | None) -> bool:
    """True when the first pass should not be trusted: outside the allowed set, or a shaky guess."""
    if not detected or detected in ("unknown", "auto"):
        return False
    if detected not in allowed():
        return True
    return probability is not None and probability < MIN_CONFIDENCE and detected != "en-IN"


# Telugu and Hindi written in English letters ("aidu vandalu", "kitna paisa"). Speech-to-text often returns this, and the
# code used to read it as English, which left the reply language to the model. Words that are also English are left out.
_ROMAN = {
    "te-IN": {"aidu", "vandalu", "vanda", "veyyi", "veyyilu", "rendu", "moodu", "naalugu", "enimidi", "tommidi", "entha", "ela",
              "cheppu", "cheppandi", "undi", "ledu", "kaadu", "naaku", "nenu", "meeru", "ippudu", "rupayalu", "dabbulu", "pampu",
              "chudu", "chupinchu", "pettandi", "kavali", "emiti", "enti", "ekkada", "eppudu", "telugu", "avunu", "sare"},
    "hi-IN": {"kitna", "kitne", "paanch", "panch", "hazaar", "hazar", "lakh", "paisa", "paise", "rupaye", "kya", "nahi", "mujhe",
              "mera", "meri", "bhejo", "dikhao", "batao", "kaise", "abhi", "karo", "chahiye", "aaj", "kal", "hindi", "kholo",
              "bolo", "samjhao", "acha", "theek"},
}


def detect(text: str, reported: str | None = None) -> str:
    """The language of THIS message: its script when it is Telugu or Hindi letters, romanised Telugu or Hindi when two or more
    of their common words appear (one is enough in a very short message), otherwise English."""
    from .voice import transcript_language
    found = transcript_language(text or "", reported)
    if found != "en-IN":
        return found
    words = {w for w in re.findall(r"[a-z]+", (text or "").lower())}
    hits = {code: len(words & vocab) for code, vocab in _ROMAN.items()}
    best = max(hits, key=hits.get)
    if hits[best] >= 2 or (hits[best] == 1 and len(words) <= 3):
        return best
    return "en-IN"


def prompt(current: str | None = None) -> str:
    """One instruction for model prompts. With the user's current message it names the reply language outright, because
    'the language they used last' let one earlier Hindi turn pull English questions into Hindi."""
    if only_english():
        return ("The user chose English only. Always reply in English, whatever language their message is in, not even one word in "
                "another language. Do not translate their message or comment on its language. Digits in it are exact: never change a number.")
    names = ", ".join(NAMES.get(c, c) for c in allowed())
    if current is not None and current.strip():
        code = detect(current)
        if code in allowed():
            return (f"The user speaks {names}. The user's CURRENT message is in {NAMES.get(code, code)}: reply in {NAMES.get(code, code)}"
                    f"{' (Telugu or Devanagari letters, not English letters)' if code != 'en-IN' else ''}, whatever language earlier "
                    f"messages used. Never switch to any other language, not even for a single word or mid-sentence. "
                    f"Amounts: digits in the message are exact; never change a number.")
    return (f"The user speaks {names}. Reply in the language of their CURRENT message: an English message gets an English reply "
            f"(even if earlier messages were Hindi or Telugu), a Telugu message gets Telugu, a Hindi message gets Hindi. Only if you "
            f"truly cannot tell, use the language they used last. Never switch to any other language, not even for a single word "
            f"or mid-sentence.")
