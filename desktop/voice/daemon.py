"""Hands-free Slipstream: "Hey Slipstream, ..." heard and answered on this PC.

One process owns the microphone. Speech is turned into text on this PC (faster-whisper), sent to the running backend over
its HTTP API, and the answer is read out with the Windows voice. It never presses Yes for you: cards are tapped.

    python daemon.py                  listen for "Hey Slipstream"
    python daemon.py --push-to-talk   press Enter, then speak
    python daemon.py --wav file.wav   transcribe a recording and show what would be done (sends nothing)
"""
from __future__ import annotations

import argparse
import os
import queue
import socket
import subprocess
import sys

import core

RATE, FRAME = 16000, 480                      # 30 ms frames
ONE_OWNER_PORT = 47653


def transcriber():
    from faster_whisper import WhisperModel
    model = WhisperModel(os.getenv("VOICE_STT_MODEL", "base.en"), device="cpu", compute_type="int8")

    def run(audio) -> str:
        segments, _ = model.transcribe(audio, language="en", beam_size=1, vad_filter=True,
                                       hotwords="Slipstream", condition_on_previous_text=False)
        return " ".join(s.text.strip() for s in segments if s.no_speech_prob < 0.6).strip()
    return run


def speak(text: str) -> None:
    """The built-in Windows voice. The text goes in on stdin, so nothing in it can become a command."""
    if sys.platform != "win32" or not text:
        return
    subprocess.run(["powershell", "-NoProfile", "-Command",
                    "Add-Type -AssemblyName System.Speech; (New-Object System.Speech.Synthesis.SpeechSynthesizer).Speak("
                    "[Console]::In.ReadToEnd())"], input=text[:1200], text=True, timeout=90, check=False,
                   creationflags=subprocess.CREATE_NO_WINDOW)


class Backend:
    def __init__(self) -> None:
        import httpx
        token = os.getenv("APP_TOKEN", "")
        self.http = httpx.Client(base_url=os.getenv("SLIPSTREAM_URL", "http://127.0.0.1:8080"), timeout=150,
                                 headers={"X-Equal-Token": token} if token else {})

    def stop(self) -> str:
        self.http.post("/api/v1/stop").raise_for_status()
        return "Stopped."

    def ask(self, command: str) -> str:
        r = self.http.post("/api/v1/tasks", json={"instruction": command, "source": "voice"})
        r.raise_for_status()
        result = r.json().get("result") or {}
        return result.get("spoken") or "I'm on it."


def listen(push_to_talk: bool) -> None:
    import numpy as np
    import sounddevice as sd

    owner = socket.socket()
    try:
        owner.bind(("127.0.0.1", ONE_OWNER_PORT))          # held until we exit: a second listener cannot start
    except OSError:
        raise SystemExit("Another Slipstream voice daemon already owns the microphone.") from None
    hear, backend = transcriber(), Backend()
    frames: queue.Queue = queue.Queue()
    cut = core.Utterances(threshold=float(os.getenv("VOICE_THRESHOLD", "0.012")))
    awake = False
    with sd.InputStream(samplerate=RATE, blocksize=FRAME, channels=1, dtype="float32",
                        callback=lambda data, *_: frames.put(data[:, 0].copy())):
        while True:
            if push_to_talk:
                input("[mic off] Press Enter to speak, Ctrl+C to quit ")
                frames.queue.clear()
                cut.reset()
                awake = True
            print("[mic on] listening", flush=True)
            utterance = None
            while utterance is None:
                f = frames.get()
                utterance = cut.feed(f, float(np.sqrt(np.mean(f * f))))
            heard = hear(np.concatenate(utterance))
            what, command = core.decide(heard, awake)
            awake = what == "listen"
            if what == "ignore":
                continue
            print(f"[heard] {heard}", flush=True)
            try:
                answer = "Yes?" if what == "listen" else backend.stop() if what == "stop" else backend.ask(command)
            except Exception as e:  # noqa: BLE001 - say it, keep listening
                answer = "I couldn't reach Slipstream."
                print(f"[error] {e}", flush=True)
            print(f"[says] {answer}", flush=True)
            speak(answer)
            frames.queue.clear()                           # do not transcribe our own voice
            cut.reset()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--push-to-talk", action="store_true")
    ap.add_argument("--wav")
    args = ap.parse_args()
    if args.wav:
        heard = transcriber()(args.wav)
        print(f"heard={heard!r} -> {core.decide(heard, False)}")
        return
    try:
        listen(args.push_to_talk)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
