"""The speech models: fetched once, checked against a pinned SHA-256, kept beside the daemon (never in git)."""
from __future__ import annotations

import hashlib
import tarfile
import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[2] / "backend"))
from app import speech_engines  # noqa: E402 - standard library only

HERE = speech_engines.home() / "models"
_BASE = "https://github.com/k2-fsa/sherpa-onnx/releases/download/"
# name -> (url, sha256). The speaker model is WeSpeaker ResNet34 trained on VoxCeleb (CC-BY-4.0); Kokoro is Apache-2.0.
FILES = {
    "speaker.onnx": (_BASE + "speaker-recongition-models/wespeaker_en_voxceleb_resnet34.onnx", "6928c40c3b5c695352998c261cb6f2250c4e52a991e324c0f63c2e10fe7c31f8"),
    "kokoro.tar.bz2": (_BASE + "tts-models/kokoro-int8-multi-lang-v1_0.tar.bz2",
                       "72c347230107ef8a31098ec4d468a605244beef5f1ed00db97efa13518800653"),
}
NOT_INSTALLED = "{} is not installed. Install it in Settings > Voice and audio."
KOKORO_DIR = HERE / "kokoro-int8-multi-lang-v1_0"


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while block := f.read(1 << 20):
            h.update(block)
    return h.hexdigest()


def fetch(name: str) -> Path:
    url, want = FILES[name]
    path = HERE / name
    if not path.exists():
        import httpx
        HERE.mkdir(exist_ok=True)
        part = path.with_suffix(path.suffix + ".part")
        with httpx.stream("GET", url, follow_redirects=True, timeout=60) as r, part.open("wb") as f:
            r.raise_for_status()
            for block in r.iter_bytes(1 << 20):
                f.write(block)
        part.replace(path)
    if _sha256(path) != want:
        path.unlink()
        raise RuntimeError(f"{name} does not match its expected checksum; it was deleted. Nothing was loaded.")
    return path


def speaker() -> Path:
    return fetch("speaker.onnx")


def kokoro() -> Path:
    if not (KOKORO_DIR / "model.int8.onnx").exists():
        archive = fetch("kokoro.tar.bz2")
        with tarfile.open(archive) as tar:
            tar.extractall(HERE, filter="data")            # "data" refuses paths that leave the folder
        archive.unlink()
    return KOKORO_DIR


def moonshine(arch) -> str:
    """The folder of a Moonshine English model that is already here. Only install.py downloads one."""
    from moonshine_voice import download
    info = download.find_model_info("en", arch)
    folder = HERE / info["download_url"].removeprefix("https://")
    official = speech_engines.registry()["moonshine"]["folder"]
    if speech_engines.notes().get("moonshine", {}).get("removed") or not (
            speech_engines.model_folder("moonshine") if folder == HERE / official
            else all((folder / f).is_file() for f in download.get_components_for_model_info(info))):
        raise RuntimeError(NOT_INSTALLED.format("Moonshine"))
    return str(folder)
