"""How Slipstream is called: its nickname, or "Slipstream" unless that is switched off, with or without a greeting ("hey") in
front. The one place that says what a valid name is and whether speech was addressed to it. Used by the bar, the web app
(through wake_ear) and the voice daemon, so it imports only the standard library.

The name must come first. Anywhere else ("I spoke to Pilot"), or when it is only talked about ("Pilot is a good name"), it is
ordinary talk."""
from __future__ import annotations

import re

DEFAULT, GREETING, OWN = "Pilot", "Hey", "Slipstream"
WINDOW_S = 8                     # after "Pilot" alone (or a tap on the mic) the next sentence needs no name for this long
_HEY = {"hey", "hay", "hei", "hi", "hello"}     # "hey", how speech-to-text writes it, and what people say instead
_LEAD = {"um", "uh", "so", "ok", "okay"}
_HEY_INDIC = {"హే", "హేయ్", "हे", "हेय"}
_ABOUT = {"is", "was", "are", "were", "has", "had", "will", "would", "said", "says", "and", "or"}       # "Pilot was late"
_NOT_NAMES = {"hey", "you", "there", "everyone", "everybody", "guys", "man", "the", "and", "stop", "cancel", "abort", "wait",
              "yes", "okay", "please", "what", "who", "how", "why", "when", "where", "this", "that", "open", "close", "play"}
_SMALL = {"it", "out", "at", "to", "the"}       # "hey, pull it up" is not "pilot"
_WORD = re.compile(r"[^\W_]+(?:['’][^\W_]+)?")
_STOP = re.compile(r"^\W*(?:please\W+)?(?:stop|cancel|abort)(?:\W+(?:it|that|everything|now|please))*\W*$", re.I)


def valid_nickname(name: object) -> str:
    """The tidied nickname, or ValueError with a sentence to show the user."""
    name = " ".join(name.split()) if isinstance(name, str) else ""
    if not name:
        raise ValueError("Type a nickname.")
    letters = name.replace(" ", "")
    if len(letters) < 3 or len(name) > 20:
        raise ValueError("Use 3 to 20 letters.")
    if not re.fullmatch(r"[A-Za-z]+(?: [A-Za-z]+)?", name):
        raise ValueError("Use one or two words in English letters, with no numbers or symbols.")
    if not all(re.search(r"[aeiouy]", w, re.I) for w in name.split()) or re.search(r"(.)\1\1|[^aeiouy ]{5}", name, re.I):
        raise ValueError("Pick a name that can be said out loud.")
    if _NOT_NAMES & set(name.lower().split()):
        raise ValueError("That word comes up in ordinary talk. Pick something more distinctive.")
    return name


def valid_greeting(word: object) -> str:
    """The tidied word that may come before the name, or ValueError with a sentence to show the user."""
    word = word.strip() if isinstance(word, str) else ""
    if not re.fullmatch(r"[A-Za-z]{2,12}", word) or word.lower() in _NOT_NAMES - {"hey", "okay"}:
        raise ValueError("Use one everyday word for the greeting, such as Hey, Hello or Okay.")
    return word


def _greetings(greeting: str) -> set[str]:
    return _HEY if greeting.lower() == "hey" else {greeting.lower()}


def without_greeting(text: str, greeting: str = GREETING) -> str:
    words = [w.lower() for w in _WORD.findall(text or "")]
    return " ".join(words[1:] if len(words) > 1 and words[0] in _greetings(greeting) else words)


def valid_heard(value: object) -> str:
    """Up to five spellings, joined by "|", that the recognizer wrote when the user said the name."""
    parts = [" ".join(_WORD.findall(p)).lower() for p in value.split("|")] if isinstance(value, str) else []
    parts = list(dict.fromkeys(p for p in parts if p))[-5:]
    for p in parts:
        if len(p.split()) > 4 or not 3 <= len(p.replace(" ", "")) <= 30 or p in _NOT_NAMES | _HEY | _LEAD or is_stop(p):
            raise ValueError(f"“{p}” comes up in ordinary talk or is too long. Say only the name, and try again.")
    return "|".join(parts)


def phrase(nickname: str) -> str:
    """What the user is told to say. The greeting is optional, so it is left out."""
    return nickname


def _distance(a: str, b: str) -> int:
    prev = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        cur = [i]
        for j, y in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (x != y)))
        prev = cur
    return prev[-1]


def _spoken(word: str) -> str:
    """Spellings that sound alike made the same, for a name after a greeting: "raw you" is "raju", "slips dream" is "slipstream"."""
    return re.sub(r"(?<=.)y(?=[aeiou])", "j", word).replace("z", "s").replace("d", "t")


def _sounds_like(heard: str, name: str) -> bool:
    """Looser than _is_name: only after a greeting, where a wrong match is rare."""
    if not name.endswith("s"):
        heard = re.sub(r"['’]?s$", "", heard)                                # "hey pilots"
    heard, name = _spoken(heard), _spoken(name)
    vowels = [len(re.findall(r"[aeiouy]+", w)) for w in (heard, name)]
    return heard[:1] == name[:1] and vowels[0] == vowels[1] and len(_consonants(name)) >= 2 and _consonants(heard) == _consonants(name)


def _consonants(word: str) -> str:
    """What a misspelling keeps: "pylot" and "pilot" are both plt, "pivot" is pvt."""
    word = re.sub(r"[ckq]+", "k", word.replace("ph", "f"))
    return re.sub(r"(.)\1+", r"\1", re.sub(r"[aeiouyhw]", "", word))


def _is_name(heard: str, name: str) -> bool:
    if heard == name:
        return True
    sound = _consonants(name)
    if len(re.findall(r"[aeiouy]+", heard)) != len(re.findall(r"[aeiouy]+", name)):       # "plot" is not "pilot"
        return False
    return len(sound) >= 3 and _consonants(heard) == sound and _distance(heard, name) <= (1 if len(name) < 8 else 2)


def after_wake(text: str, nickname: str = DEFAULT, greeting: str = GREETING, slipstream: bool = True, also: str = "",
               typed: bool = False) -> str | None:
    """What was said after the wake phrase ("" if only the phrase), or None when it was not addressed to us.
    also: how the recognizer wrote the name when this user said it (valid_heard).
    typed: a written message, where the name alone counts only before a comma or the like ("pilot training near me")."""
    text = text or ""
    words = list(_WORD.finditer(text))
    hello = _greetings(greeting)
    if words and words[0].group().lower() in _LEAD - hello:
        words = words[1:]
    if not words:
        return None
    first = words[0].group().lower()
    greeted = first in hello
    rest = words[1:] if greeted else words
    for taught in also.lower().split("|") if also else ():                 # may include the greeting: "Hebrew" for "Hey bro"
        n = len(taught.split())
        for start in (words, rest):
            if [w.group().lower() for w in start[:n]] == taught.split():
                after = text[start[n - 1].end():]
                if start is not words or greeted or _called(taught, after, taught, n, typed):
                    return _tidy(after)
    for name in (nickname.replace(" ", "").lower(), *([OWN.lower()] if slipstream else [])):
        if any(first.startswith(h) and _is_name(first[len(h):], name) for h in hello):       # "heypilot"
            return _tidy(text[words[0].end():])
        for count in (1, 2, 3):                                        # the recognizer may split the name: "slip stream"
            part = rest[:count]
            if len(part) < count or re.search(r"[.?!]", text[words[0].end():part[-1].start()]):
                break                                                  # "Hey. Pilot is a good name.": two sentences
            said, after = "".join(w.group().lower() for w in part), text[part[-1].end():]
            if greeted and (_is_name(said, name) or _sounds_like(said, name) and part[-1].group().lower() not in _SMALL) or not greeted and _called(said, after, name, count, typed):
                return _tidy(after)
    return None


def _tidy(after: str) -> str:
    """The request without the punctuation before it. Whisper writes silence after the name as "// //": that is no request."""
    return after.lstrip(" ,.!?:;-–—").strip() if re.search(r"\w", after) else ""


def _called(said: str, after: str, name: str, count: int, typed: bool) -> bool:
    """The name alone, with no greeting: is it a call, or talk about it?"""
    if not (_is_name(said, name) if count == 1 else said == name):
        return False
    if re.match(r"\s*(?:[,.!?:;–—]|$)", after):
        return True
    following = _WORD.search(after)
    return not typed and not (following and following.group().lower() in _ABOUT)


def command_from(cloud: str, local: str, nickname: str, greeting: str = GREETING, slipstream: bool = True, also: str = "") -> str:
    """The command in a better transcript of a clip the local recognizer already found the wake phrase in. That transcript
    may spell the phrase in another script; when the phrase cannot be found in it, the local wording is used."""
    found = after_wake(cloud, nickname, greeting, slipstream, also)
    if found is not None:
        return found
    words = (cloud or "").split()
    if words and words[0].strip(",.!?") in _HEY_INDIC:
        return " ".join(words[1 + len(nickname.split()):]).strip()
    letters = [c for c in cloud or "" if c.isalpha()]
    if sum(c > "\u02ff" for c in letters) * 2 > len(letters):              # another script: the local recognizer only knows
        start = (local or "").split()[:1]                                  # English, so a stray greeting beats its guess
        alone = start and _is_name(start[0].strip(",.!?").lower(), nickname.split()[0].lower())
        return " ".join(words[len(nickname.split()):]) if alone else cloud.strip()
    return after_wake(local, nickname, greeting, slipstream, also) or ""


def is_stop(text: str) -> bool:
    return bool(_STOP.match(text or ""))
