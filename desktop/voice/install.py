"""Installs, checks and removes a speech engine. Started by Slipstream (Settings > Voice and audio) or by install.ps1 -Voice.

    python install.py install|repair|verify|uninstall moonshine|whisper

Every package and model file comes from its official address and must match the version and SHA-256 kept in
requirements.lock and engines.json. Prints one JSON object per line: {"stage", "done", "total", "text"}, {"log"},
{"error"} or {"ok"}. Needs only the standard library: it runs before the voice environment exists."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.append(str(HERE.parents[1] / "backend"))
from app import speech_engines as engines  # noqa: E402

MB = 1 << 20
RUNTIME_MB = 700                 # the voice environment (measured 410 MB) and pip's temporary files
SPARE_MB = 200
CLIP, CLIP_WORDS = HERE / "selftest.flac", ("calculator", "music")
HIDDEN = {"creationflags": 0x08000000} if os.name == "nt" else {}


class Failed(Exception):
    """Said to the user as it is."""


def say(**message) -> None:
    print(json.dumps(message), flush=True)           # if Slipstream is gone this fails, which ends the installation


def stage(name: str, text: str, done: int = 0, total: int = 0) -> None:
    say(stage=name, text=text, done=done, total=total)


def check_computer(name: str) -> None:
    stage("check", "Checking this computer")
    if platform.machine().lower() not in ("amd64", "x86_64", *(() if os.name == "nt" else ("arm64", "aarch64"))):
        raise Failed("Speech recognition on this computer needs a 64-bit Intel or AMD processor.")
    if not (3, 11) <= sys.version_info[:2] <= (3, 13):
        raise Failed(f"It needs Python 3.11 to 3.13; Slipstream is running on {platform.python_version()}.")
    need = SPARE_MB + (0 if engines.runtime_ready(engines.registry()[name]["package"]) else RUNTIME_MB)
    if not engines.model_folder(name):
        need += sum(f["size"] for f in engines.registry()[name]["files"]) // MB
    place = engines.home()
    place.mkdir(parents=True, exist_ok=True)
    free = shutil.disk_usage(place).free // MB
    say(log=f"{free} MB free, {need} MB needed, in {place}")
    if free < need:
        raise Failed(f"Not enough free space: it needs about {need} MB and this drive has {free} MB.")


# ---- the runtime -------------------------------------------------------------------------------------------------------------
def install_runtime() -> None:
    """The voice programs' own Python environment, never the one Slipstream runs in."""
    python, mark = engines.venv_python(), engines.unfinished()
    ours = not python.is_file() or engines.notes().get("runtime", {}).get("ours", False)
    stage("runtime", "Preparing its own space for the speech programs")
    # our own folder may have been left half made (Slipstream closed meanwhile): python is there and pip is not
    works = ["-m", "pip", "install", "--help"] if ours else ["-c", ""]
    if not python.is_file() or subprocess.run([str(python), *works], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **HIDDEN).returncode:
        engines.note("runtime", ours=ours)
        run([sys.executable, "-m", "venv", "--clear", str(python.parents[1])], "The environment could not be created.")
    mark.touch()
    lock = HERE / "requirements.lock"
    total = len(re.findall(r"^[a-z0-9][\w.-]*==", lock.read_text(encoding="utf-8"), re.M))
    seen: set[str] = set()

    def progress(line: str) -> None:
        if found := re.match(r"(?:Collecting|Requirement already satisfied:) ([\w.-]+)", line):
            seen.add(found[1].lower())
            stage("runtime", f"Downloading the speech programs: {found[1]}", len(seen), max(total, len(seen)))
        elif line.startswith("Installing collected"):
            stage("runtime", "Installing the speech programs (this can take a minute)")
    # --isolated: a pip.conf on this computer cannot point it at another package source
    run([str(python), "-m", "pip", "--isolated", "--disable-pip-version-check", "--no-input", "install", "--require-hashes",
         "--only-binary", ":all:", "--no-color", "--progress-bar", "off", "-r", str(lock)],
        "The speech programs could not be downloaded. Check the internet connection and try again.", progress)
    mark.unlink()
    engines.note("runtime", lock=engines.lock_id(), ours=ours)


def run(command: list[str], problem: str, on_line=lambda line: None) -> None:
    p = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                         encoding="utf-8", errors="replace", **HIDDEN)
    for line in p.stdout:
        say(log=line.rstrip()[:500])
        on_line(line)
    if p.wait():
        raise Failed(problem)


# ---- the model ---------------------------------------------------------------------------------------------------------------
def sha256(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def install_model(name: str) -> None:
    """Downloads what is missing or damaged. A file gets its real name only after its checksum matched, and a download that
    was cut off goes on from where it stopped."""
    engine, folder = engines.registry()[name], engines.own_folder(name)
    total, before = sum(f["size"] for f in engine["files"]), 0
    folder.mkdir(parents=True, exist_ok=True)
    for f in engine["files"]:
        path = folder / f["name"]
        if not (path.is_file() and path.stat().st_size == f["size"] and sha256(path) == f["sha256"]):
            download(engine["url"] + f["name"], path, f, lambda n, b=before: stage(
                "model", f"Downloading the {engine['name']} model", b + n, total))
        before += f["size"]
        stage("model", f"Downloading the {engine['name']} model", before, total)


def download(url: str, path: Path, want: dict, on_bytes) -> None:
    part = path.with_name(path.name + ".part")
    have = part.stat().st_size if part.is_file() else 0
    if have >= want["size"]:
        part.unlink()
        have = 0
    try:
        request = urllib.request.Request(url, headers={"User-Agent": "Slipstream", **({"Range": f"bytes={have}-"} if have else {})})
        with urllib.request.urlopen(request, timeout=30) as r:
            if r.status != 206:                              # the server starts from the beginning again
                have = 0
            shown = 0.0
            with part.open("ab" if have else "wb") as f:
                while block := r.read(1 << 18):
                    f.write(block)
                    have += len(block)
                    if have > want["size"]:
                        break
                    if time.monotonic() - shown > 0.25:
                        shown = time.monotonic()
                        on_bytes(have)
    except (urllib.error.URLError, OSError) as e:
        say(log=f"{url}: {type(e).__name__}: {e}")
        raise Failed("The download stopped. Check the internet connection and press Retry: it goes on from where it was.") from e
    if have < want["size"]:
        raise Failed("The download stopped early. Press Retry: it goes on from where it was.")
    if have != want["size"] or sha256(part) != want["sha256"]:
        part.unlink()
        raise Failed(f"{path.name} did not match its checksum, so it was deleted and nothing was installed. Press Retry.")
    part.replace(path)


def check_model(name: str) -> None:
    folder, files = engines.model_folder(name), engines.registry()[name]["files"]
    if not folder:
        raise Failed("Some of its model files are missing. Press Repair.")
    for i, f in enumerate(files):
        stage("verify", "Checking the model files", i, len(files))
        if sha256(folder / f["name"]) != f["sha256"]:
            raise Failed(f"{f['name']} is damaged. Press Repair to download it again.")


# ---- the test ----------------------------------------------------------------------------------------------------------------
def try_it(name: str) -> None:
    """The real engine reads a short recording, in a program of its own. Only this makes an engine count as installed."""
    stage("test", "Testing it on a short recording")
    try:
        p = subprocess.run([str(engines.venv_python()), str(HERE / "stt.py"), "--engine", name, str(CLIP)], capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=240, stdin=subprocess.DEVNULL,
                           env={**os.environ, "SLIPSTREAM_VOICE_HOME": str(engines.home()), "PYTHONIOENCODING": "utf-8"}, **HIDDEN)
    except subprocess.TimeoutExpired as e:
        raise Failed("The test did not finish within four minutes.") from e
    say(log=(p.stdout + p.stderr).strip()[-1500:])
    heard = p.stdout.strip().splitlines()[-1].lower() if p.stdout.strip() else ""
    if p.returncode or not all(w in heard for w in CLIP_WORDS):
        raise Failed("It was downloaded but could not read the test recording. The log says why.")


# ---- commands ------------------------------------------------------------------------------------------------------------------
def install(name: str, repair: bool = False) -> None:
    check_computer(name)
    engines.note(name, removed=None, failed="Its installation was not finished.")
    try:
        saved = engines.notes().get("runtime", {}).get("lock")
        if repair or not engines.runtime_ready(engines.registry()[name]["package"]) or (saved and saved != engines.lock_id()):
            install_runtime()
        found = engines.model_folder(name)
        if not found or found == engines.own_folder(name):
            install_model(name)
        else:
            try:
                check_model(name)
            except Failed:                                   # another program's copy is damaged: get our own, leave theirs
                install_model(name)
        try_it(name)
    except Failed as e:
        engines.note(name, failed=str(e))
        raise
    engines.note(name, failed=None, verified=time.time())


def verify(name: str) -> None:
    try:
        check_model(name)
        try_it(name)
    except Failed as e:
        engines.note(name, failed=str(e))
        raise
    engines.note(name, failed=None, verified=time.time())


def uninstall(name: str) -> None:
    """Deletes this engine's own model. A copy in the shared Hugging Face folder may belong to another program: it stays."""
    stage("remove", "Removing the model")
    engines.note(name, removed=True, verified=None, failed=None)
    folder = engines.own_folder(name)
    if folder.is_dir():
        shutil.rmtree(folder)
    runtime = engines.venv_python().parents[1]
    if not engines.installed() and engines.notes().get("runtime", {}).get("ours") and runtime.is_dir():
        stage("remove", "Removing the speech programs")
        shutil.rmtree(runtime)
        engines.note("runtime", lock=None, ours=None)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("action", choices=["install", "repair", "verify", "uninstall"])
    ap.add_argument("engine", choices=list(engines.registry()))
    args = ap.parse_args()
    try:
        {"install": install, "repair": lambda n: install(n, repair=True), "verify": verify, "uninstall": uninstall}[args.action](args.engine)
    except Failed as e:
        say(error=str(e))
        return 1
    except OSError as e:
        say(error=f"Windows refused a file operation ({e.strerror or type(e).__name__}). Close other programs and try again."
            if os.name == "nt" else f"A file operation failed: {e}")
        return 1
    say(ok=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
