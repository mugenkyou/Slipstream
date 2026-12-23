"""The speech engines for this PC: where they live and what is really installed. Standard library only, because the backend,
the voice programs (desktop/voice) and the installer script (desktop/voice/install.py) all use it.

`desktop/voice/engines.json` lists each engine's official files with their size and SHA-256. An engine counts as installed
only when the voice runtime and every one of its files are there, and its last install was not left unfinished."""
from __future__ import annotations

import functools
import hashlib
import json
import os
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
CODE = REPO / "desktop" / "voice"


def home() -> Path:
    """The folder with the runtime (.venv) and the models. The packaged app's own folder is replaced by every upgrade, so
    there it is beside the user's data."""
    if given := os.getenv("SLIPSTREAM_VOICE_HOME"):
        return Path(given)
    if (REPO / "runtime" / "python" / "python.exe").is_file() and not (CODE / ".venv").is_dir():
        local = Path(os.getenv("LOCALAPPDATA") or Path.home()) / "Slipstream" / "data"
        return Path(os.getenv("DATA_DIR") or local) / "voice"
    return CODE


@functools.lru_cache(maxsize=1)
def registry() -> dict:
    try:
        return json.loads((CODE / "engines.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):                          # a hosted copy ships without the voice folder
        return {}


def venv_python(at: Path | None = None) -> Path:
    return (at or home()) / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def _packages(at: Path) -> list[Path]:
    return [at / ".venv" / "Lib" / "site-packages"] if os.name == "nt" else list((at / ".venv" / "lib").glob("python*/site-packages"))


def unfinished(at: Path | None = None) -> Path:
    """This file exists while the runtime is being installed, so a half-made one is never used."""
    return (at or home()) / ".venv" / ".installing"


def runtime_ready(package: str = "", at: Path | None = None) -> bool:
    at = at or home()
    names = [package] if package else [e["package"] for e in registry().values()]
    return venv_python(at).is_file() and not unfinished(at).exists() and any((d / n).is_dir() for d in _packages(at) for n in names)


def lock_id() -> str:
    try:
        return hashlib.sha256((CODE / "requirements.lock").read_bytes().replace(b"\r\n", b"\n")).hexdigest()[:16]
    except OSError:
        return ""


# ---- what the installer remembers: {"runtime": {"lock", "ours"}, "<engine>": {"verified", "failed", "removed"}} --------------
def notes() -> dict:
    try:
        return json.loads((home() / "installed.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def note(name: str, **values) -> None:
    path, saved = home() / "installed.json", notes()
    entry = {k: v for k, v in {**saved.get(name, {}), **values}.items() if v is not None}
    path.parent.mkdir(parents=True, exist_ok=True)
    new = path.with_suffix(".new")
    new.write_text(json.dumps({**saved, name: entry}, indent=1), encoding="utf-8")
    new.replace(path)


# ---- models ----------------------------------------------------------------------------------------------------------------
def _hub() -> Path:
    root = os.getenv("HF_HUB_CACHE") or (Path(os.environ["HF_HOME"]) / "hub" if os.getenv("HF_HOME") else "")
    return Path(root) if root else Path.home() / ".cache" / "huggingface" / "hub"


def own_folder(name: str) -> Path:
    return home() / "models" / registry()[name]["folder"]


def complete(folder: Path, name: str) -> bool:
    try:
        return all((folder / f["name"]).stat().st_size == f["size"] for f in registry()[name]["files"])
    except OSError:
        return False


def model_folder(name: str) -> Path | None:
    """The complete model: ours, or a copy another program already downloaded to the shared Hugging Face folder."""
    engine = registry().get(name)
    if not engine or notes().get(name, {}).get("removed"):
        return None
    folders = [own_folder(name)] + ([_hub() / engine["shared"]] if engine.get("shared") else [])
    return next((f for f in folders if complete(f, name)), None)


def state(name: str) -> dict:
    """installed | update | broken | not_installed, and for "broken" what is wrong in plain words."""
    engine, saved = registry()[name], notes()
    entry, folder, own = saved.get(name, {}), model_folder(name), own_folder(name)
    runtime = runtime_ready(engine["package"])
    out = {"state": "not_installed", "problem": "", "verified": entry.get("verified"), "folder": str(folder or ""),
           "shared": bool(folder and folder != own), "partial": False}
    if entry.get("removed"):
        return out
    if entry.get("failed"):
        return {**out, "state": "broken", "problem": entry["failed"]}
    if folder and runtime:
        old = saved.get("runtime", {}).get("lock")
        return {**out, "state": "update" if old and old != lock_id() else "installed"}
    if not folder and entry.get("verified"):
        return {**out, "state": "broken", "problem": "Some of its model files are missing or damaged."}
    if folder and folder == own:
        return {**out, "state": "broken", "problem": "Its model is here, but the program that runs it is not."}
    return {**out, "partial": own.is_dir() and any(own.iterdir())}


def installed() -> list[str]:
    return [name for name in registry() if state(name)["state"] in ("installed", "update")]


def was_installed() -> bool:
    """An engine is, or was, set up here: when it cannot run now (damaged, or being repaired) speech must not go online instead."""
    saved = notes()
    return any(state(n)["state"] != "not_installed" or (saved.get(n, {}).get("verified") and not saved[n].get("removed")) for n in registry())


if __name__ == "__main__":
    print(json.dumps({n: state(n) for n in registry()}, indent=1), file=sys.stdout)
