"""The wake phrase, "Hey <nickname>": the one place that says what a valid nickname is and whether speech was addressed to
Slipstream. Used by the bar, the web app (through wake_ear) and the voice daemon, so it imports only the standard library.

Conservative on purpose: "hey" must come first and the name right after it. The name anywhere else ("Pilot is a good
name", "I spoke to Pilot") is ordinary talk."""
from __future__ import annotations

import re

DEFAULT = "Pilot"
WINDOW_S = 8                     # after "Hey Pilot" alone (or a tap on the mic) the next sentence needs no name for this long
_HEY = {"hey", "hay", "hei"}     # how speech-to-text writes "hey"
_LEAD = {"um", "uh", "so", "ok", "okay"}
_HEY_INDIC = {"హే", "హేయ్", "हे", "हेय"}
_NOT_NAMES = {"hey", "you", "there", "everyone", "everybody", "guys", "man", "the", "and", "stop", "cancel", "abort", "wait",
              "yes", "okay", "please", "what", "who", "how", "why", "when", "where", "this", "that", "open", "close", "play"}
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


def phrase(nickname: str) -> str:
    return f"Hey {nickname}"


def _distance(a: str, b: str) -> int:
    prev = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        cur = [i]
        for j, y in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (x != y)))
        prev = cur
    return prev[-1]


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


def after_wake(text: str, nickname: str = DEFAULT) -> str | None:
    """What was said after the wake phrase ("" if only the phrase), or None when it was not addressed to us."""
    text = text or ""
    words = list(_WORD.finditer(text))
    if words and words[0].group().lower() in _LEAD:
        words = words[1:]
    if not words:
        return None
    name, first = nickname.replace(" ", "").lower(), words[0].group().lower()
    if first in _HEY:
        rest = words[1:]
    elif first.startswith("hey") and _is_name(first[3:], name):       # "heypilot"
        return text[words[0].end():].lstrip(" ,.!?:;-–—").strip()
    else:
        return None
    for count in (1, 2, 3):                                            # the recognizer may split the name: "slip stream"
        part = rest[:count]
        if len(part) < count:
            return None
        between = text[words[0].end():part[-1].start()]
        if re.search(r"[.?!]", between):                               # "Hey. Pilot is a good name.": two sentences
            return None
        if _is_name("".join(w.group().lower() for w in part), name):
            return text[part[-1].end():].lstrip(" ,.!?:;-–—").strip()
    return None


def command_from(cloud: str, local: str, nickname: str) -> str:
    """The command in a better transcript of a clip the local recognizer already found the wake phrase in. That transcript
    may spell the phrase in another script; when the phrase cannot be found in it, the local wording is used."""
    found = after_wake(cloud, nickname)
    if found is not None:
        return found
    words = (cloud or "").split()
    if words and words[0].strip(",.!?") in _HEY_INDIC:
        return " ".join(words[1 + len(nickname.split()):]).strip()
    letters = [c for c in cloud or "" if c.isalpha()]
    if sum(c > "\u02ff" for c in letters) * 2 > len(letters):              # another script: the local recognizer only knows
        return cloud.strip()                                               # English, so a stray greeting beats its guess
    return after_wake(local, nickname) or ""


def is_stop(text: str) -> bool:
    return bool(_STOP.match(text or ""))
