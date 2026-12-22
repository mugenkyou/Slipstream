"""Compare speech-to-text engines on the same recordings. Runs on this PC; recordings stay outside the repository.

    python benchmarks/stt_bench.py fetch                 real Indian English speakers (public datasets, see SOURCES)
    python benchmarks/stt_bench.py synth                 the commands below in synthetic voices (marked synthetic)
    python benchmarks/stt_bench.py record                YOUR voice: reads each command to you, then records your microphone
    python benchmarks/stt_bench.py run moonshine whisper [--set mine] [--json out.json]

Use desktop\\voice\\.venv\\Scripts\\python. `sarvam` is a third engine for `run`: it SENDS the recordings to the hosted service
configured in .env and uses your credit, so it only runs when named, and never on your own recordings without --send-mine."""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
import urllib.parse
import urllib.request
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VOICE = ROOT / "desktop" / "voice"
DATA = Path(os.getenv("STT_BENCH_DATA") or Path(os.getenv("LOCALAPPDATA") or Path.home()) / "slipstream-stt-bench")
RATE = 16000
SOURCES = {"commonvoice": ("WillHeld/india_accent_cv", "sentence", 100),                       # Mozilla Common Voice, CC0
           "nptel": ("skbose/indian-english-nptel-v0", "transcription_normalised", 30)}       # lecture speech, technical words
COMMANDS = [
    "Hey Pilot, open Chrome", "Hey Pilot, stop", "open YouTube, GitHub and Google Maps",
    "Can you open MrBeast's YouTube channel, Bangalore to Delhi on Google Maps and calculate thirty plus forty four",
    "open Visual Studio Code and close Notepad", "remind me in ten minutes to call the bank",
    "send a WhatsApp message to Ravi saying I will be late", "what is on my screen", "scroll down a little",
    "search for the latest FastAPI documentation", "open the terminal and run git status",
    "turn the volume down and pause the video", "move this window to the left half of the screen",
    "summarise my last five emails", "delete the second file in the downloads folder",
    "open Spotify and play some relaxing music while I finish writing the project report for tomorrow morning",
    "what is the weather in Hyderabad this evening", "book a cab from Bangalore airport to Indiranagar",
    "create a new branch called fix login and open a pull request", "how is the stock market today",
]
_NUMBERS = {w: str(i) for i, w in enumerate("zero one two three four five six seven eight nine ten".split())}
_SAME = {"thirty": "30", "forty": "40", "summarize": "summarise", "mr": "mister", "ok": "okay", "whats": "what is", "im": "i am",
         "ill": "i will", "its": "it is", "dont": "do not", "cant": "can not", "cannot": "can not", "thats": "that is"}


def normal(text: str) -> list[str]:
    """Words as they are compared: no case or punctuation, and spelling choices that sound the same are one word."""
    text = re.sub(r"['’]", "", text.lower())
    text = re.sub(r"\b(\d+) ?\+ ?(\d+)\b", r"\1 plus \2", text)
    text = re.sub(r"\bmr\.? ?beasts?\b", "mrbeast", text).replace("whats app", "whatsapp").replace("you tube", "youtube").replace("git hub", "github")
    text = re.sub(r"\b(thirty|forty)[- ](one|two|three|four|five|six|seven|eight|nine)\b",
                  lambda m: str(int(_SAME[m[1]]) + int(_NUMBERS[m[2]])), text)
    words = re.findall(r"\w+", text)
    return " ".join(_SAME.get(w, _NUMBERS.get(w, w)) for w in words).split()


def edits(a, b) -> int:
    prev = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        cur = [i]
        for j, y in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[-1] + 1, prev[j - 1] + (x != y)))
        prev = cur
    return prev[-1]


def score(rows: list[dict]) -> dict:
    """WER and CER over all words together, and how many sentences came out with no mistake at all."""
    pairs = [(normal(r["text"]), normal(r["heard"])) for r in rows]
    chars = [("".join(a), "".join(b)) for a, b in pairs]
    return {"clips": len(rows), "wer": sum(edits(a, b) for a, b in pairs) / max(1, sum(len(a) for a, _ in pairs)),
            "cer": sum(edits(a, b) for a, b in chars) / max(1, sum(len(a) for a, _ in chars)),
            "perfect": sum(a == b for a, b in pairs) / max(1, len(rows))}


def write_wav(path: Path, audio, rate: int = RATE) -> None:
    import numpy as np
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes((np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes())


def add(name: str, rows: list[dict]) -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    (DATA / f"{name}.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{name}: {len(rows)} recordings in {DATA}")


def fetch() -> None:
    from concurrent.futures import ThreadPoolExecutor

    def get(url: str) -> bytes:
        for wait in (2, 8, 20, 0):                         # the host limits how fast it may be asked
            try:
                with urllib.request.urlopen(url, timeout=30) as r:
                    return r.read()
            except OSError:
                if not wait:
                    raise
                time.sleep(wait)
        raise AssertionError

    for name, (dataset, field, want) in SOURCES.items():
        def rows(offset: int, dataset=dataset) -> dict:
            q = urllib.parse.urlencode({"dataset": dataset, "config": "default", "split": "train", "offset": offset, "length": 1})
            return json.loads(get(f"https://datasets-server.huggingface.co/rows?{q}"))
        total = rows(0)["num_rows_total"]

        def one(i: int, name=name, field=field, step=total // want) -> dict | None:
            # spread evenly over the dataset, so many different speakers
            try:
                row = rows(i * step)["rows"][0]["row"]
                audio = row["audio"][0]
                path = DATA / name / f"{i:03}.{audio['type'].split('/')[-1]}"
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(get(audio["src"]))
                return {"file": str(path), "text": row[field], "synthetic": False}
            except (OSError, KeyError, IndexError) as e:
                print(f"  {name} {i}: {type(e).__name__}")
                return None
        with ThreadPoolExecutor(2) as pool:
            add(name, [r for r in pool.map(one, range(want)) if r])


def synth() -> None:
    """The commands in synthetic voices, clean, noisy and quiet. Easier than real speech: good for finding faults, not for accuracy.

    The Windows voice (American) says every sentence. Kokoro's Hindi voices (an Indian accent) say only the sentences whose
    every word is in its word list: it silently skips the others ("Spotify"), and the reference would be wrong."""
    import numpy as np
    sys.path.insert(0, str(VOICE))
    os.environ["VOICE_TTS"] = "kokoro"
    import speech
    import stt
    rng, rows = np.random.default_rng(1), []

    def windows(text: str, path: Path, i: int) -> None:
        subprocess.run(["powershell", "-NoProfile", "-Command", "Add-Type -AssemblyName System.Speech; "
                        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; $s.SelectVoice($s.GetInstalledVoices()"
                        f"[{i} % $s.GetInstalledVoices().Count].VoiceInfo.Name); $s.SetOutputToWaveFile($env:OUT); "
                        "$s.Speak([Console]::In.ReadToEnd()); $s.Dispose()"], input=text, text=True, check=True, env={**os.environ, "OUT": str(path)})

    make, known = None, set()
    if (VOICE / "models" / "kokoro-int8-multi-lang-v1_0").exists():
        lexicon = VOICE / "models" / "kokoro-int8-multi-lang-v1_0" / "lexicon-us-en.txt"
        known = {line.split()[0].lower() for line in lexicon.read_text(encoding="utf-8").splitlines() if line.strip()}
        os.environ["VOICE_SPEAKER"] = "31"                     # hf_alpha, a Hindi voice
        make = speech.kokoro_engine()

    def kokoro(text: str, path: Path, i: int) -> None:
        said, rate = make(text)
        write_wav(path, np.asarray(said), rate)
    jobs = [("windows", windows, t) for t in COMMANDS] if os.name == "nt" else []
    jobs += [("indian", kokoro, t) for t in COMMANDS if make and set(re.findall(r"[\w']+", t.lower())) <= known]
    for i, (voice, say, text) in enumerate(jobs):
        raw = DATA / "synth" / f"{i:03}_raw.wav"
        raw.parent.mkdir(parents=True, exist_ok=True)
        say(text, raw, i)
        clean = np.concatenate([np.zeros(4800, np.float32), stt.samples(raw), np.zeros(4800, np.float32)])
        raw.unlink()
        loud = max(float(np.sqrt((clean ** 2).mean())), 1e-6)
        for kind, audio in (("clean", clean), ("noisy", clean + rng.normal(0, loud / 10 ** (10 / 20), len(clean)).astype(np.float32)),
                            ("quiet", clean * 0.02 / loud)):
            path = DATA / "synth" / f"{i:03}_{kind}.wav"
            write_wav(path, audio)
            rows.append({"file": str(path), "text": text, "synthetic": True, "kind": kind, "voice": voice})
    add("synth", rows)


def record() -> None:
    """Your own microphone, through the daemon's own capture and cutting, so that is tested too."""
    sys.path.insert(0, str(VOICE))
    import daemon
    print("Say each sentence the way you normally would, after pressing Enter. Ctrl+C stops early.\n"
          f"The recordings stay on this PC, in {DATA / 'mine'}. Delete that folder whenever you like.\n")
    rows, heard = [], daemon.utterances(push_to_talk=True)
    try:
        for i, text in enumerate(COMMANDS):
            print(f"\n{i + 1}/{len(COMMANDS)}  Say:  {text}")
            path = DATA / "mine" / f"{i:03}.wav"
            write_wav(path, next(heard))
            rows.append({"file": str(path), "text": text, "synthetic": False})
    except KeyboardInterrupt:
        print()
    finally:
        add("mine", rows)


def _peak_mb() -> float:
    """The most memory this process has used."""
    if os.name != "nt":
        import resource
        return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
    import ctypes
    from ctypes import wintypes

    class Counters(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("faults", wintypes.DWORD)] + [(n, ctypes.c_size_t) for n in (
            "peak", "now", "a", "b", "c", "d", "e", "f")]
    c = Counters(cb=ctypes.sizeof(Counters))
    ctypes.windll.kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    ctypes.windll.psapi.GetProcessMemoryInfo(wintypes.HANDLE(ctypes.windll.kernel32.GetCurrentProcess()), ctypes.byref(c), c.cb)
    return c.peak / 1e6


def worker(engine: str, manifest: str) -> None:
    """One engine in its own process, so memory and load time are its own."""
    rows = json.loads(Path(manifest).read_text(encoding="utf-8"))
    sys.path.insert(0, str(VOICE))
    if engine == "sarvam":
        sys.path.insert(0, str(ROOT / "backend"))
        os.chdir(ROOT / "backend")
        import asyncio

        from app import keystore, voice
        keystore.load()                                        # the key saved in Settings
        started, load = time.perf_counter(), 0.0
        loop = asyncio.new_event_loop()

        def hear(path: str) -> str:
            data = Path(path).read_bytes()
            return loop.run_until_complete(voice.transcribe(data, Path(path).name, "audio/wav", use_keyterms=False))["text"]
        model = voice.settings.sarvam_stt_model
    else:
        import stt
        started = time.perf_counter()
        r = stt.Recognizer(engine)
        if r.engine != engine:
            raise SystemExit(f"{engine} did not load: {r.note}")
        load, model = time.perf_counter() - started, r.model

        def hear(path: str) -> str:
            return r(path).text
        hear(rows[0]["file"])                                  # the first call also warms caches: not counted
    out, cpu, began = [], time.process_time(), time.perf_counter()
    for row in rows:
        t = time.perf_counter()
        try:
            heard, error = hear(row["file"]), ""
        except Exception as e:  # noqa: BLE001 - a failure is a result here
            heard, error = "", f"{type(e).__name__}: {e}"
        out.append({**row, "heard": heard, "error": error, "seconds": time.perf_counter() - t})
    wall = time.perf_counter() - began
    print("RESULT " + json.dumps({"engine": engine, "model": model, "load_s": load, "peak_mb": _peak_mb(),
                                  "cpu_cores": (time.process_time() - cpu) / wall, "rows": out}))


def run(engines: list[str], sets: list[str], out: str, send_mine: bool) -> None:
    sys.path.insert(0, str(VOICE))
    import stt
    names = sets or [n for n in ("mine", *SOURCES, "synth") if (DATA / f"{n}.json").exists()]
    if not names:
        raise SystemExit("No recordings yet: run `fetch`, `synth` or `record` first.")
    rows = []
    for n in names:
        for i, row in enumerate(json.loads((DATA / f"{n}.json").read_text(encoding="utf-8"))):
            audio = stt.samples(row["file"])                   # every engine gets the very same 16 kHz mono file
            path = DATA / "run" / f"{n}_{i:03}.wav"
            write_wav(path, audio)
            rows.append({**row, "file": str(path), "set": n + ("-" + row["kind"] if "kind" in row else ""), "audio_s": len(audio) / RATE})
    results = []
    for engine in engines:
        mine = [r for r in rows if engine != "sarvam" or send_mine or r["set"] != "mine"]
        manifest = DATA / "run.json"
        manifest.write_text(json.dumps(mine), encoding="utf-8")
        python = ROOT / "backend/.venv/Scripts/python.exe" if engine == "sarvam" else sys.executable
        p = subprocess.run([str(python), __file__, "worker", engine.split(":")[0], str(manifest)], capture_output=True, text=True,
                           encoding="utf-8", errors="replace",
                           env={**os.environ, "PYTHONIOENCODING": "utf-8", **dict(x.split("=") for x in engine.split(":")[1:])})
        line = next((x for x in p.stdout.splitlines() if x.startswith("RESULT ")), "")
        if not line:
            print(f"{engine}: failed\n{(p.stdout + p.stderr)[-1500:]}")
            continue
        r = json.loads(line[7:])
        r["engine"] = engine
        results.append(r)
    show(results)
    if out:
        Path(out).write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")


def show(results: list[dict]) -> None:
    print(f"\n{'engine':34}{'set':16}{'clips':>6}{'WER':>8}{'CER':>8}{'perfect':>9}{'failed':>8}")
    for r in results:
        for name in [*dict.fromkeys(x["set"] for x in r["rows"]), "ALL"]:
            rows = [x for x in r["rows"] if name in ("ALL", x["set"])]
            s = score(rows)
            failed = sum(bool(x["error"]) for x in rows)
            print(f"{r['engine'][:33]:34}{name:16}{s['clips']:6}{s['wer']:8.1%}{s['cer']:8.1%}{s['perfect']:9.0%}{failed:8}")
    print(f"\n{'engine':34}{'model':22}{'load s':>8}{'median s':>10}{'p95 s':>8}{'RTF':>7}{'cores':>7}{'peak MB':>9}")
    for r in results:
        t = sorted(x["seconds"] for x in r["rows"])
        rtf = sum(t) / sum(x["audio_s"] for x in r["rows"])
        print(f"{r['engine'][:33]:34}{r['model'][:21]:22}{r['load_s']:8.2f}{t[len(t) // 2]:10.2f}{t[int(len(t) * .95)]:8.2f}{rtf:7.2f}"
              f"{r['cpu_cores']:7.1f}{r['peak_mb']:9.0f}")


def main() -> None:
    if sys.argv[1:2] == ["worker"]:
        return worker(*sys.argv[2:4])
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("what", choices=["fetch", "synth", "record", "run"])
    ap.add_argument("engines", nargs="*")
    ap.add_argument("--set", action="append", default=[])
    ap.add_argument("--json", default="")
    ap.add_argument("--send-mine", action="store_true")
    a = ap.parse_args()
    if a.what == "run":
        run(a.engines or ["moonshine", "whisper"], a.set, a.json, a.send_mine)
    else:
        {"fetch": fetch, "synth": synth, "record": record}[a.what]()


if __name__ == "__main__":
    main()
