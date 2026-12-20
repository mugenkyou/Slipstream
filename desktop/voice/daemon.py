"""Hands-free Slipstream: "Hey Slipstream, ..." heard and answered on this PC.

One process owns the microphone. Speech becomes text on this PC (faster-whisper), goes to the running backend over its
HTTP API, and the answer is spoken. It keeps listening while it works and talks, so "Hey Slipstream, stop" is always
heard. It never presses Yes for you: cards are tapped.

    python daemon.py                  listen for "Hey Slipstream"
    python daemon.py --push-to-talk   press Enter, then speak
    python daemon.py --enroll         Voice ID: record your voice, then answer only you
    python daemon.py --forget-voice   delete the voiceprint
    python daemon.py --wav file.wav   transcribe a recording and show what would be done (sends nothing)
"""
from __future__ import annotations

import argparse
import os
import queue
import socket
import sys
import threading
import time
from pathlib import Path

import core
import speech
import voiceid

RATE, FRAME = 16000, 480                      # 30 ms frames
ONE_OWNER_PORT = 47653
# "en" is what is tested. A multilingual model (VOICE_STT_MODEL=small) with VOICE_LANGUAGE=hi or te transcribes offline,
# but those two are untested and the wake phrase must still come out in English letters.
LANGUAGE = os.getenv("VOICE_LANGUAGE", "en")


def transcriber():
    from faster_whisper import WhisperModel
    name = os.getenv("VOICE_STT_MODEL", "base.en" if LANGUAGE == "en" else "small")
    model = WhisperModel(name, device="cpu", compute_type="int8")

    def run(audio) -> str:
        segments, _ = model.transcribe(audio, language=LANGUAGE, beam_size=1, vad_filter=True, hotwords="Slipstream",
                                       condition_on_previous_text=False)
        return " ".join(s.text.strip() for s in segments if s.no_speech_prob < 0.6).strip()
    return run


class Backend:
    def __init__(self) -> None:
        import httpx
        root = Path(__file__).resolve().parents[2]
        sys.path.append(str(root / "desktop"))
        import service
        token = os.getenv("APP_TOKEN", "") or service.saved_token(root, root / "backend" / os.getenv("DATA_DIR", "data"))
        self.http = httpx.Client(base_url=os.getenv("SLIPSTREAM_URL", "http://127.0.0.1:8080"), timeout=150,
                                 headers={"X-Equal-Token": token} if token else {})

    def stop(self) -> str:
        self.http.post("/api/v1/stop", timeout=10).raise_for_status()
        return "Stopped."

    def ask(self, command: str) -> str:
        r = self.http.post("/api/v1/tasks", json={"instruction": command, "source": "voice"})
        r.raise_for_status()
        result = r.json().get("result") or {}
        return result.get("spoken") or "I'm on it."


class Conversation:
    """What to do with each thing heard. Requests run on their own thread so listening never stops."""

    def __init__(self, backend, speaker) -> None:
        self.backend, self.speaker = backend, speaker
        self.awake_until = 0.0
        self._turn = 0                                   # a stop or a newer request makes older answers stale

    def heard(self, text: str) -> str:
        talking = self.speaker.busy()
        if talking:
            what, command = core.while_speaking(text, self.speaker.saying)
        else:
            what, command = core.decide(text, time.monotonic() < self.awake_until)
        self.awake_until = 0.0
        if what == "ignore":
            return what
        print(f"[heard] {text}", flush=True)
        self.speaker.cancel()                            # barge-in
        self._turn += 1
        if what == "listen":
            self.awake_until = time.monotonic() + 8      # the next sentence needs no name, for a little while
            self._say("Yes?")
        elif what == "stop":
            threading.Thread(target=self._run, args=(self._turn, self.backend.stop), daemon=True).start()
        else:
            threading.Thread(target=self._run, args=(self._turn, lambda: self.backend.ask(command)), daemon=True).start()
        return what

    def _run(self, turn: int, call) -> None:
        try:
            answer = call()
        except Exception as e:  # noqa: BLE001 - say it, keep listening
            print(f"[error] {e}", flush=True)
            answer = "I couldn't reach Slipstream."
        if turn == self._turn:
            self._say(answer)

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
    cut = core.Utterances(threshold=float(os.getenv("VOICE_THRESHOLD", "0.012")))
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
    hear, speaker = transcriber(), speech.Speaker(speech.kokoro_engine())
    talk = Conversation(Backend(), speaker)
    owner_only = voiceid.Embedder() if voiceid.enrolled() else None
    for audio in utterances(push_to_talk):
        text = hear(audio)
        # "stop" is obeyed from anyone: stopping is always the safe direction
        if owner_only and not core.is_stop(core.after_wake(text) or text) and text and not voiceid.is_owner(owner_only(audio)):
            print("[voice id] not your voice; ignored", flush=True)
            continue
        if push_to_talk:
            talk.awake_until = time.monotonic() + 60
        talk.heard(text)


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
        heard = transcriber()(args.wav)
        print(f"heard={heard!r} -> {core.decide(heard, False)}")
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
