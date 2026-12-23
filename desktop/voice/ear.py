"""Speech to text for the backend (backend/app/wake_ear.py), on this PC. It opens no microphone and no network.

In: one JSON line {"bytes": n, "name": nickname, "engine": "moonshine" or "whisper", "fallback": bool}, then n bytes
of audio (none: just load the engine). Out: one JSON line, {"text", "unsure", "engine", "model", "note"} or {"error"}."""
from __future__ import annotations

import json
import os
import sys


def main() -> None:
    replies = os.fdopen(os.dup(sys.stdout.fileno()), "w", encoding="utf-8", buffering=1)
    os.dup2(sys.stderr.fileno(), sys.stdout.fileno())       # a library that prints must not corrupt the replies
    import stt
    stdin, hear = sys.stdin.buffer, None
    while header := stdin.readline():
        ask = json.loads(header)
        audio = stdin.read(ask["bytes"])
        try:
            fallback = ask.get("fallback", True)
            if hear is None or (hear.wanted, hear.fallback) != (ask["engine"], fallback):
                hear = None                                 # free the old model before loading the next
                hear = stt.Recognizer(ask["engine"], fallback)
            heard = hear(audio, ask["name"]) if audio else stt.Heard("")
            reply = {**heard._asdict(), "engine": hear.engine, "model": hear.model, "note": hear.note}
        except RuntimeError as e:
            reply = {"error": str(e)}
        except Exception as e:  # noqa: BLE001 - one bad recording must not end the listener
            reply = {"error": f"Could not read that recording ({type(e).__name__})."}
        replies.write(json.dumps(reply) + "\n")


if __name__ == "__main__":
    main()
