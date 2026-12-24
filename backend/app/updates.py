"""Updates of the installed Windows app, from this project's GitHub releases and nowhere else.

Check -> the user presses Download -> every check below passes -> the user presses Install -> the desktop app (desktop/shell.py)
starts the installer, which closes Slipstream, replaces it and opens it again. Nothing is downloaded or run without those two
presses. The user's data is in another folder, which the installer never touches.

What a download has to pass: the exact file name for its version, from this repository's release address, redirected only to
GitHub's own storage; the size and the SHA-256 the release states; a Slipstream installer of that version inside; and its
Windows signature when it has one. The releases are not code-signed yet, so the checksum shows that the file is what the
GitHub release holds, not who made it: the page says so."""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import httpx
from fastapi import APIRouter, HTTPException, Request

from . import desktop_app, slipstream
from .config import REPO_DIR, settings
from .desktop_app import guard

log = logging.getLogger("slipstream.updates")
REPO = "mugenkyou/Slipstream"
RELEASES = f"https://api.github.com/repos/{REPO}/releases?per_page=30"
PAGE = f"https://github.com/{REPO}/releases"
FILES = f"https://github.com/{REPO}/releases/download/"
STORAGE = {"release-assets.githubusercontent.com", "objects.githubusercontent.com"}       # where GitHub redirects a download
MAX_BYTES = 1_000_000_000
DAY = 86400


class UpdateError(RuntimeError):
    """Said to the user as it is."""


def version(text: str) -> tuple[int, int, int] | None:
    """(1, 10, 0) for "1.10.0" or "v1.10.0". None for anything else, a prerelease such as 1.1.0-rc.1 included."""
    m = re.fullmatch(r"v?(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)", text or "", re.ASCII)
    return tuple(map(int, m.groups())) if m else None


def installer_name(number: str) -> str:
    return f"Slipstream-Setup-{number}.exe"


def pick(releases: list[dict]) -> dict | None:
    """The newest stable release that has an installer for Windows, as {version, notes, url, size, sha256, sums, page, published}."""
    best = None
    for r in releases:
        tag = str(r.get("tag_name") or "")
        if r.get("draft") or r.get("prerelease") or not version(tag):
            continue
        number, files = tag.removeprefix("v"), {a.get("name"): a for a in r.get("assets") or []}
        setup, sums = files.get(installer_name(number)), files.get("SHA256SUMS.txt")
        if not setup or setup.get("browser_download_url") != f"{FILES}{tag}/{installer_name(number)}":
            continue
        if best and version(best["version"]) >= version(number):
            continue
        digest = str(setup.get("digest") or "")
        best = {"version": number, "notes": str(r.get("body") or "")[:20000], "url": setup["browser_download_url"],
                "size": int(setup.get("size") or 0), "sha256": digest.removeprefix("sha256:").lower() if digest.startswith("sha256:") else "",
                "sums": f"{FILES}{tag}/SHA256SUMS.txt" if sums else "", "page": f"{PAGE}/tag/{tag}", "published": r.get("published_at") or ""}
    return best


# ---- what is remembered: DATA_DIR/updates.json ---------------------------------------------------------------------------
def _folder() -> Path:
    return settings.data_dir / "updates"


def _saved() -> dict:
    try:
        out = json.loads((settings.data_dir / "updates.json").read_text(encoding="utf-8"))
        return out if isinstance(out, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(**values) -> None:
    path = settings.data_dir / "updates.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    new = path.with_suffix(".new")
    new.write_text(json.dumps({**_saved(), **values}), encoding="utf-8")
    new.replace(path)


def kind() -> str:
    """installed: updated from here. portable, source: their files are the user's to replace."""
    if sys.platform != "win32" or not (REPO_DIR / "Slipstream.exe").is_file():
        return "source"
    return "installed" if any(REPO_DIR.glob("unins*.exe")) else "portable"


def newer(found: dict | None) -> bool:
    return bool(found) and (version(found.get("version", "")) or (0, 0, 0)) > version(desktop_app.VERSION)


# ---- the network -----------------------------------------------------------------------------------------------------------
def _client() -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=httpx.Timeout(20, read=60), headers={"User-Agent": "Slipstream-updater"}, follow_redirects=False)


async def check() -> dict | None:
    try:
        async with _client() as c:
            r = await c.get(RELEASES, headers={"Accept": "application/vnd.github+json"})
    except httpx.HTTPError as exc:
        raise UpdateError("GitHub could not be reached. Check your internet connection and try again.") from exc
    if r.status_code == 404:                               # what GitHub says for a private repository too
        raise UpdateError("Slipstream's releases are not public on GitHub right now, so updates cannot be checked.")
    if r.status_code in (403, 429):
        raise UpdateError("GitHub is limiting requests from this network. Try again in an hour.")
    try:
        found = pick(r.json()) if r.status_code == 200 else None
    except (ValueError, TypeError, AttributeError) as exc:
        raise UpdateError("GitHub sent an answer that could not be read. Try again later.") from exc
    if r.status_code != 200:
        raise UpdateError(f"GitHub answered with an error ({r.status_code}). Try again later.")
    _save(checked=time.time(), found=found)
    return found


async def _open(c: httpx.AsyncClient, url: str) -> httpx.Response:
    """The file behind a release address. GitHub answers with one redirect to its storage; no other host is ever asked."""
    if not url.startswith(FILES):
        raise UpdateError("The download is not from Slipstream's GitHub releases, so it was not started.")
    r = await c.send(c.build_request("GET", url), stream=True)
    if r.is_redirect:
        to = r.headers.get("location", "")
        await r.aclose()
        target = httpx.URL(to)
        if target.scheme != "https" or target.host not in STORAGE:
            raise UpdateError("The download was redirected somewhere unexpected, so it was stopped.")
        r = await c.send(c.build_request("GET", target), stream=True)
    if r.status_code != 200:
        await r.aclose()
        raise UpdateError(f"The download did not start (GitHub answered {r.status_code}).")
    return r


async def _checksum(c: httpx.AsyncClient, found: dict) -> str:
    """The SHA-256 the release states: in GitHub's own record of the file, in SHA256SUMS.txt, or both, and then the same."""
    listed = ""
    if found["sums"]:
        r = await _open(c, found["sums"])
        try:
            text = (await r.aread())[:10000].decode("ascii", "replace")
        finally:
            await r.aclose()
        name = re.escape(installer_name(found["version"]))
        m = re.search(rf"^([0-9a-fA-F]{{64}}) [ *]{name}\s*$", text, re.M)
        listed = m.group(1).lower() if m else ""
    known = {s for s in (listed, found["sha256"]) if s}
    if len(known) != 1:
        raise UpdateError("This release has no checksum that can be trusted, so it was not downloaded." if not known else
                          "The release states two different checksums, so it was not downloaded.")
    return known.pop()


# ---- is it really our installer? -------------------------------------------------------------------------------------------
def sha256(path: Path) -> str:
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def file_info(path: Path) -> dict:
    """{"product", "version"} from the Windows version resource of a program; {} when it has none."""
    import ctypes
    from ctypes import wintypes
    api = ctypes.windll.version
    size = api.GetFileVersionInfoSizeW(str(path), None)
    data = ctypes.create_string_buffer(size or 1)
    if not size or not api.GetFileVersionInfoW(str(path), 0, size, data):
        return {}
    at, length = ctypes.c_void_p(), wintypes.UINT()

    def ask(what: str) -> bool:
        return bool(api.VerQueryValueW(data, what, ctypes.byref(at), ctypes.byref(length))) and bool(length.value)
    if not ask("\\VarFileInfo\\Translation"):
        return {}
    language, page = ctypes.cast(at, ctypes.POINTER(wintypes.WORD))[0:2]

    def text(name: str) -> str:
        return ctypes.wstring_at(at.value, length.value).split("\0")[0].strip() if ask(f"\\StringFileInfo\\{language:04x}{page:04x}\\{name}") else ""
    return {"product": text("ProductName"), "version": text("FileVersion")}


def signature(path: Path) -> tuple[str, str]:
    """(status, signer) from Windows: "NotSigned", "Valid", or what is wrong with it."""
    out = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command",
         "$s = Get-AuthenticodeSignature -LiteralPath $env:SLIPSTREAM_CHECK; \"$($s.Status)|$($s.SignerCertificate.Subject)\""],
        capture_output=True, text=True, timeout=120, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        env={**os.environ, "SLIPSTREAM_CHECK": str(path)})
    status, _, signer = out.stdout.strip().partition("|")
    return status or "Unknown", signer


def inspect(path: Path, number: str) -> bool:
    """Raises UpdateError unless this is Slipstream's installer of that version. Returns whether it is signed."""
    info = file_info(path)
    if info.get("product") != "Slipstream" or info.get("version") not in (number, f"{number}.0"):
        raise UpdateError("The downloaded file is not the Slipstream installer it should be, so it was deleted.")
    status, signer = signature(path)
    if status not in ("Valid", "NotSigned"):
        raise UpdateError("The downloaded file has a damaged or untrusted signature, so it was deleted.")
    own = REPO_DIR / "Slipstream.exe"
    if own.is_file():
        ours, by = signature(own)
        if ours == "Valid" and (status, signer) != ("Valid", by):       # once signed, always signed by the same publisher
            raise UpdateError("The downloaded file is not signed by Slipstream's publisher, so it was deleted.")
    return status == "Valid"


# ---- the one download ------------------------------------------------------------------------------------------------------
class Job:
    def __init__(self) -> None:
        self.stage, self.done, self.total, self.error = "", 0, 0, ""        # stage: "", downloading, checking
        self.task: asyncio.Task | None = None

    def start(self, found: dict) -> None:
        self.stage, self.done, self.total, self.error = "downloading", 0, found["size"], ""
        self.task = asyncio.create_task(self._run(found))

    async def _run(self, found: dict) -> None:
        part = _folder() / (installer_name(found["version"]) + ".part")
        try:
            await self._download(found, part)
        except UpdateError as exc:
            self.error = str(exc)
        except asyncio.CancelledError:
            pass                                            # the user pressed Cancel, or Slipstream is closing
        except httpx.HTTPError:
            self.error = "The download was interrupted. Check your internet connection and try again."
        except (OSError, subprocess.SubprocessError) as exc:
            self.error = f"The update could not be saved or checked: {exc}"
        finally:
            self.stage = ""
            part.unlink(missing_ok=True)
            if self.error:
                log.warning("update %s: %s", found["version"], self.error)

    async def _download(self, found: dict, part: Path) -> None:
        if not 0 < found["size"] <= MAX_BYTES:
            raise UpdateError("The release states an impossible file size, so it was not downloaded.")
        shutil.rmtree(_folder(), ignore_errors=True)        # only ever holds an earlier download
        _folder().mkdir(parents=True)
        if shutil.disk_usage(_folder()).free < found["size"] * 6:           # the download, the unpacked app and the old one
            raise UpdateError("There is not enough free space on this drive for the update.")
        seen = hashlib.sha256()
        async with _client() as c:
            wanted = await _checksum(c, found)
            r = await _open(c, found["url"])
            try:
                with open(part, "wb") as f:
                    async for chunk in r.aiter_bytes():
                        self.done += len(chunk)
                        if self.done > found["size"]:
                            raise UpdateError("The download is larger than the release says, so it was stopped.")
                        seen.update(chunk)
                        f.write(chunk)
            finally:
                await r.aclose()
        if self.done != found["size"]:
            raise UpdateError("The download was interrupted. Check your internet connection and try again.")
        if seen.hexdigest() != wanted:
            raise UpdateError("The downloaded file does not match its checksum, so it was deleted. Try again.")
        self.stage = "checking"
        ready = part.with_suffix("")                        # without .part
        part.replace(ready)
        try:
            signed = await asyncio.to_thread(inspect, ready, found["version"])
        except BaseException:
            ready.unlink(missing_ok=True)
            raise
        _save(ready={"version": found["version"], "sha256": wanted, "signed": signed})

    async def cancel(self) -> None:
        if self.task and not self.task.done():
            self.task.cancel()
            await asyncio.wait([self.task])


job = Job()


def ready() -> Path | None:
    """The checked installer, if it is newer than this app and still there."""
    r = _saved().get("ready")
    path = _folder() / installer_name(r["version"]) if r and version(r.get("version", "")) else None
    return path if path and newer(r) and path.is_file() else None


def finish() -> None:
    """At start: did the update that was being installed work? What it leaves behind is shown in Settings > About."""
    saved = _saved()
    if goal := saved.get("installing"):
        worked = version(desktop_app.VERSION) >= (version(goal) or (0, 0, 0))
        (log.info if worked else log.warning)("update to %s: %s", goal, "installed" if worked else "not installed")
        _save(installing=None, result={"version": goal, "ok": worked})
    if not ready():
        shutil.rmtree(_folder(), ignore_errors=True)


async def loop() -> None:
    """Look for an update once a day and say it once per version. Nothing is downloaded."""
    if kind() != "installed":
        return
    while True:
        try:
            wait = _saved().get("checked", 0) + DAY - time.time()
            await asyncio.sleep(min(max(wait, 60), DAY))
            found = await check()
            if newer(found) and _saved().get("told") != found["version"]:
                slipstream.queue_command({"cmd": "update_found"})
                _save(told=found["version"])
        except UpdateError as exc:
            log.info("update check: %s", exc)
            await asyncio.sleep(DAY / 4)
        except OSError as exc:
            log.warning("update check: %s", exc)
            await asyncio.sleep(DAY / 4)


def state() -> dict:
    saved = _saved()
    found = saved.get("found")
    available = newer(found)
    return {"version": desktop_app.VERSION, "kind": kind(), "checked": saved.get("checked"), "available": available,
            "latest": {k: found[k] for k in ("version", "notes", "page", "published", "size")} if found else None,
            "stage": job.stage, "done": job.done, "total": job.total, "error": job.error,
            "ready": saved["ready"] if ready() and not job.stage else None, "installing": bool(saved.get("installing")),
            "result": saved.get("result"), "page": PAGE}


router = APIRouter(prefix="/api/v1/desktop/update")


@router.get("")
def update_state(request: Request):
    guard(request)
    return state()


@router.post("/check")
async def update_check(request: Request):
    guard(request)
    try:
        await check()
    except UpdateError as exc:
        raise HTTPException(502, str(exc)) from exc
    return state()


@router.post("/download")
async def update_download(request: Request):
    guard(request)
    found = _saved().get("found")
    if kind() != "installed":
        raise HTTPException(409, "Only the installed Windows app can update itself.")
    if not newer(found):
        raise HTTPException(409, "There is no newer version to download.")
    if not job.stage:
        _save(ready=None, result=None)
        job.start(found)
    return state()


@router.post("/cancel")
async def update_cancel(request: Request):
    guard(request)
    await job.cancel()
    return state()


@router.post("/install")
async def update_install(request: Request):
    """The user said yes: the desktop app starts the installer on its next heartbeat (it survives this service being closed)."""
    guard(request)
    if kind() != "installed" or not desktop_app.under_shell() or not slipstream.running():
        raise HTTPException(409, "Open the installed Slipstream app to update it.")
    if not ready():
        raise HTTPException(409, "Download the update first.")
    _save(installing=_saved()["ready"]["version"], result=None)
    slipstream.queue_command({"cmd": "install_update"})
    return state()


@router.get("/installer")
def update_installer(request: Request):
    """For the desktop app, right before it starts the file: checked again, because it may have been waiting for days."""
    guard(request)
    path, saved = ready(), _saved()
    if not path or not saved.get("installing"):
        raise HTTPException(409, "There is no update to install.")
    if sha256(path) != saved["ready"]["sha256"]:
        path.unlink(missing_ok=True)
        _save(installing=None, ready=None, result={"version": saved["installing"], "ok": False})
        raise HTTPException(409, "The downloaded update was changed after it was checked, so it was deleted.")
    return {"path": str(path)}


@router.post("/failed")
def update_failed(request: Request):
    """The desktop app could not start the installer, or it gave up while the app was still open."""
    guard(request)
    if goal := _saved().get("installing"):
        _save(installing=None, result={"version": goal, "ok": False})
    return state()
