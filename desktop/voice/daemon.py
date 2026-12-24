"""Hands-free Slipstream: "Hey Pilot, ..." heard and answered on this PC. The nickname is set in Settings > Voice and audio.

One process owns the microphone. Speech becomes text on this PC (stt.py: Moonshine, or Whisper), goes to the running backend over its
HTTP API, and the answer is spoken. It keeps listening while it works and talks, so "Hey Pilot, stop" is always
heard. It never presses Yes for you: cards are tapped.

    python daemon.py                  listen for "Hey Pilot"
    python daemon.py --push-to-talk   press Enter, then speak
    python daemon.py --enroll         Voice ID: record your voice, then answer only you
    python daemon.py --forget-voice   delete the voiceprint
    python daemon.py --wav file.wav   transcribe a recording and show what would be done (sends nothing)
"""
from __future__ import annotations

import argparse
import enum
import os
import queue
import socket
import sys
import threading
import time
from pathlib import Path

import core
import speech
import stt
import voiceid

RATE, FRAME = stt.RATE, 480                   # 30 ms frames
ONE_OWNER_PORT = 47653


class Backend:
    def __init__(self) -> None:
        import httpx
        root = Path(__file__).resolve().parents[2]
        sys.path.append(str(root / "desktop"))
        import service
        token = os.getenv("APP_TOKEN", "") or service.saved_token(root, root / "backend" / os.getenv("DATA_DIR", "data"))
        self.http = httpx.Client(base_url=os.getenv("SLIPSTREAM_URL", "http://127.0.0.1:8080"), timeout=150,
                                 headers={"X-Equal-Token": token} if token else {})
        self.nickname, self.engine, self.fallback, self._warned = core.wake.DEFAULT, stt.MOONSHINE, True, False
        self.called: dict = {}                               # greeting, and whether "Slipstream" works too
        self.listens = True                                  # the wake phrase can be switched off in Settings
        self._refresh()
        threading.Thread(target=self._follow_nickname, daemon=True).start()

    def _refresh(self) -> None:
        try:
            r = self.http.get("/api/v1/voice/wake", timeout=5)
            r.raise_for_status()
            name = core.wake.valid_nickname(r.json().get("nickname"))
            engine = r.json().get("engine")
            self.called = {k: r.json()[k] for k in ("greeting", "slipstream", "also") if k in r.json()}
            self.fallback, self.listens = r.json().get("fallback", True), r.json().get("hands_free", True)
        except Exception as e:  # noqa: BLE001 - Slipstream may still be starting: keep the last good name and say so
            if not self._warned:
                print(f"[wake] could not read the nickname, using “{core.wake.phrase(self.nickname)}”: {e}", flush=True)
            self._warned = True
            return
        self._warned = False
        self.engine = engine if engine in stt.ENGINES else stt.MOONSHINE     # "cloud" is not for an open microphone
        if name != self.nickname:
            print(f"[wake] the wake phrase is now “{core.wake.phrase(name)}”", flush=True)
            self.nickname = name

    def _follow_nickname(self) -> None:
        """A nickname changed in Settings works here within a few seconds, with no restart."""
        while True:
            time.sleep(5)
            self._refresh()

    def stop(self) -> str:
        self.http.post("/api/v1/stop", timeout=10).raise_for_status()
        return "Stopped."

    def ask(self, command: str) -> str:
        r = self.http.post("/api/v1/tasks", json={"instruction": command, "source": "voice"})
        r.raise_for_status()
        result = r.json().get("result") or {}
        return result.get("spoken") or "I'm on it."


class State(enum.Enum):
    IDLE = "idle"                    # only the wake phrase (or "stop") does anything
    WAKE_DETECTED = "wake_detected"  # the phrase was just heard
    ACTIVE = "active"                # the phrase alone was said: the next sentence is the command, for a short while
    PROCESSING = "processing"        # a request is running or being answered; the phrase or "stop" still interrupts it


class Conversation:
    """What to do with each thing heard. Requests run on their own thread so listening never stops."""

    def __init__(self, backend, speaker) -> None:
        self.backend, self.speaker = backend, speaker
        self._state = State.IDLE
        self._opened = 0.0                               # when ACTIVE began
        self._turn = 0                                   # a stop or a newer request makes older answers stale

    @property
    def state(self) -> State:
        if self._state is State.ACTIVE and not self._listening_at(time.monotonic()):
            self._state = State.IDLE
        return self._state

    def _listening_at(self, when: float) -> bool:
        """Was the follow-up window open then? It runs from the end of our "Yes?", and nothing but the phrase renews it."""
        if self._state is not State.ACTIVE:
            return False
        return self.speaker.busy() or when <= max(self._opened, getattr(self.speaker, "ended", 0.0)) + core.wake.WINDOW_S

    def heard(self, text: str, started: float | None = None, addressed: bool = False, unsure: str = "") -> str:
        """started: when the sentence began, so a slow transcription does not close the window on it.
        addressed: the user pressed a key to say this, so it needs no wake phrase.
        unsure: why the words cannot be trusted; then nothing runs and you are asked to say it again."""
        started = time.monotonic() if started is None else started
        name, called = getattr(self.backend, "nickname", core.wake.DEFAULT), getattr(self.backend, "called", {})
        follow_up = addressed or self._listening_at(started)
        ours = self.speaker.busy() or started < getattr(self.speaker, "ended", 0.0) + 0.3      # our own voice may be in it
        if follow_up and not addressed and ours and core.is_echo(text, self.speaker.saying):
            return "ignore"                              # the end of our own "Yes?": keep waiting for the command
        if follow_up or not ours:
            what, command = core.decide(text, follow_up, name, **called)
        else:
            what, command = core.while_speaking(text, self.speaker.saying, name, **called)
        if what == "ignore":
            return what
        self._state = State.WAKE_DETECTED
        print(f"[heard] {text}", flush=True)
        self.speaker.cancel()                            # barge-in
        self._turn += 1
        if what == "listen":
            self._say("Yes?")
            self._opened, self._state = time.monotonic(), State.ACTIVE
            return what
        if what == "ask" and unsure:
            print(f"[unsure] {unsure}", flush=True)
            self._say("I didn't catch that clearly. Please say it again.")
            self._opened, self._state = time.monotonic(), State.ACTIVE
            return "unsure"
        self._state = State.PROCESSING
        call = self.backend.stop if what == "stop" else lambda: self.backend.ask(command)
        threading.Thread(target=self._run, args=(self._turn, call), daemon=True).start()
        return what

    def _run(self, turn: int, call) -> None:
        try:
            answer = call()
        except Exception as e:  # noqa: BLE001 - say it, keep listening
            print(f"[error] {e}", flush=True)
            answer = "I couldn't reach Slipstream."
        if turn == self._turn:
            self._say(answer)
            self._state = State.IDLE

    def _say(self, text: str) -> None:
        print(f"[says] {text}", flush=True)
        self.speaker.say(text)


def microphone(frames: queue.Queue):
    import sounddevice as sd
    return sd.InputStream(samplerate=RATE, blocksize=FRAME, channels=1, dtype="float32",
                          callback=lambda data, *_: frames.put(data[:, 0].copy()))


def utterances(push_to_talk: bool):
    """Yield one recording per thing said. A microphone that disappears is reopened, with growing pauses."""
    import numpy as np
    frames: queue.Queue = queue.Queue()
    cut = core.Utterances(max_s=stt.MAX_S, threshold=float(os.getenv("VOICE_THRESHOLD", "0.012")))
    wait = 1.0
    while True:
        try:
            if push_to_talk:
                input("[mic off] Press Enter to speak, Ctrl+C to quit ")
            frames.queue.clear()
            cut.reset()
            with microphone(frames) as stream:
                print("[mic on] listening", flush=True)
                wait = 1.0
                while True:
                    try:
                        f = frames.get(timeout=3)
                    except queue.Empty:
                        raise OSError(f"no sound from the microphone (active={stream.active})") from None
                    said = cut.feed(f, float(np.sqrt(np.mean(f * f))))
                    if said is not None:
                        yield np.concatenate(said)
                        if push_to_talk:
                            break                         # microphone closed again until the next Enter
        except (KeyboardInterrupt, EOFError, GeneratorExit):
            raise
        except Exception as e:  # noqa: BLE001 - unplugged headset, device taken, driver restart
            print(f"[mic] {e}; trying again in {wait:.0f} s", flush=True)
            time.sleep(wait)
            wait = min(wait * 2, 30)


def one_owner() -> socket.socket:
    owner = socket.socket()
    try:
        owner.bind(("127.0.0.1", ONE_OWNER_PORT))          # held until we exit: a second listener cannot start
    except OSError:
        raise SystemExit("Another Slipstream voice daemon already owns the microphone.") from None
    return owner


def enroll() -> None:
    embed, prints = voiceid.Embedder(), []
    print("Voice ID: say three different full sentences, pressing Enter before each.")
    for audio in utterances(push_to_talk=True):
        prints.append(embed(audio))
        print(f"  got {len(prints)} of 3")
        if len(prints) == 3:
            break
    voiceid.save(prints)
    print(f"Saved. Delete it any time with --forget-voice. ({voiceid.PRINT})")


def listen(push_to_talk: bool) -> None:
    speaker = speech.Speaker(speech.kokoro_engine())
    talk = Conversation(Backend(), speaker)
    hear = stt.Recognizer(talk.backend.engine, talk.backend.fallback)
    owner_only = voiceid.Embedder() if voiceid.enrolled() else None
    for audio in utterances(push_to_talk):
        if not push_to_talk and not getattr(talk.backend, "listens", True):
            continue
        started = time.monotonic() - len(audio) / RATE
        name = talk.backend.nickname
        if (talk.backend.engine, talk.backend.fallback) != (hear.wanted, hear.fallback):                # changed in Settings
            hear = stt.Recognizer(talk.backend.engine, talk.backend.fallback)
        try:
            text, unsure = hear(audio, name)
        except Exception as e:  # noqa: BLE001 - one bad recording must not end the listener
            print(f"[stt] {hear.engine} failed on this recording: {type(e).__name__}: {e}", flush=True)
            continue
        # "stop" is obeyed from anyone: stopping is always the safe direction
        if owner_only and not core.is_stop(core.after_wake(text, name) or text) and text and not voiceid.is_owner(owner_only(audio)):
            print("[voice id] not your voice; ignored", flush=True)
            continue
        talk.heard(text, started, addressed=push_to_talk, unsure=unsure)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--push-to-talk", action="store_true")
    ap.add_argument("--enroll", action="store_true")
    ap.add_argument("--forget-voice", action="store_true")
    ap.add_argument("--wav")
    args = ap.parse_args()
    if args.forget_voice:
        voiceid.forget()
        print("Voiceprint deleted.")
        return
    if args.wav:
        heard = stt.Recognizer(os.getenv("VOICE_STT_ENGINE", stt.MOONSHINE))(args.wav)
        print(f"heard={heard.text!r} unsure={heard.unsure!r} -> {core.decide(heard.text, False)}")
        return
    owner = one_owner()
    try:
        if args.enroll:
            enroll()
        else:
            listen(args.push_to_talk)
    except (KeyboardInterrupt, EOFError):
        pass
    finally:
        owner.close()


if __name__ == "__main__":
    main()
