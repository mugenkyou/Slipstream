"""The desktop app's side of the backend: where its data lives, which port it gets, start, watch, restart, stop.

Standard library only, and no window code, so it is tested on every OS. It only ever stops the server it started, or one
that proves (same data folder) to be this Slipstream. It never looks for processes by name."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import pathlib
import socket
import subprocess
import threading
import time
import urllib.request

HIDDEN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
DEFAULT_PORT = 8080


class StartError(RuntimeError):
    """Said to the user as it is."""


def read_env(path: pathlib.Path) -> dict:
    try:
        lines = path.read_text(encoding="utf-8-sig").splitlines()
    except OSError:
        return {}
    pairs = (line.split("=", 1) for line in lines if "=" in line and not line.lstrip().startswith("#"))
    return {k.strip(): v.split(" #")[0].strip().strip("\"'") for k, v in pairs}


class Layout:
    """An installed copy carries its own Python in runtime\\ and keeps the user's data in %LOCALAPPDATA%\\Slipstream;
    a source checkout uses backend\\.venv and backend\\data as before."""

    def __init__(self, root: pathlib.Path, environ: dict | None = None) -> None:
        environ = dict(os.environ if environ is None else environ)
        self.root = root
        self.installed = (root / "runtime" / "python" / "python.exe").is_file()
        home = pathlib.Path(environ.get("LOCALAPPDATA") or pathlib.Path.home()) / "Slipstream"
        self.env_file = home / ".env" if self.installed else root / ".env"
        self.env = {**read_env(self.env_file), **{k: v for k, v in environ.items() if v}}
        data = self.env.get("DATA_DIR")
        self.data_dir = (root / "backend" / data) if data else home / "data" if self.installed else root / "backend" / "data"
        self.python = (root / "runtime" / "python" / "python.exe" if self.installed
                       else root / "backend" / ".venv" / "Scripts" / "python.exe")

    def instance_id(self) -> str:          # must match backend/app/desktop_app.py
        return hashlib.sha256(os.path.normcase(os.path.realpath(self.data_dir)).encode()).hexdigest()[:16]

    def prefs(self) -> dict:
        try:
            return json.loads((self.data_dir / "app.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def save_prefs(self, **values) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        tmp = self.data_dir / "app.json.new"
        tmp.write_text(json.dumps({**self.prefs(), **values}, indent=2), encoding="utf-8")
        tmp.replace(self.data_dir / "app.json")

    def first_run_prefs(self) -> None:
        """Phone access is off on a new PC. Someone who already used Slipstream keeps it: their phone is paired."""
        if "lan" not in self.prefs():
            self.save_prefs(lan=(self.data_dir / "equal_companion.db").is_file())


def port_free(port: int, host: str) -> bool:
    with socket.socket() as probe:
        probe.settimeout(0.3)
        if probe.connect_ex(("127.0.0.1", port)) == 0:      # something answers there already
            return False
    with socket.socket() as s:
        try:
            s.bind((host, port))
            return True
        except OSError:
            return False


def backend_module(root: pathlib.Path, name: str):
    """One of the backend's standard-library-only modules, loaded by path: this Python has no backend packages."""
    spec = importlib.util.spec_from_file_location(f"slipstream_{name}", root / "backend" / "app" / f"{name}.py")
    if not spec or not pathlib.Path(spec.origin).is_file():
        return None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def saved_token(root: pathlib.Path, data_dir: pathlib.Path) -> str:
    module = backend_module(root, "authkey")
    return module.read(data_dir) if module else ""


class Backend:
    def __init__(self, layout: Layout, *, command: list[str] | None = None) -> None:
        self.layout = layout
        self.command = command or [str(layout.python), "-m", "app.main"]
        self.proc: subprocess.Popen | None = None
        self.pid: int | None = None
        self.stopping = False
        self.lock = threading.RLock()
        self.port = self._preferred()

    @property
    def token(self) -> str:
        """APP_TOKEN if the owner set one, else the one the service made on its first start."""
        return self.layout.env.get("APP_TOKEN", "") or saved_token(self.layout.root, self.layout.data_dir)

    def _preferred(self) -> int:
        for value in (self.layout.env.get("PORT"), self.layout.prefs().get("port")):
            if str(value or "").isdigit():
                return int(value)
        return DEFAULT_PORT

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def request(self, path: str, method: str = "GET", body: dict | None = None, timeout: float = 3) -> dict:
        headers = {"content-type": "application/json", **({"X-Equal-Token": self.token} if self.token else {})}
        req = urllib.request.Request(self.url + path, method=method, headers=headers,
                                     data=None if body is None else json.dumps(body).encode())
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.load(r)

    def health(self, port: int | None = None) -> dict | None:
        """The answer of OUR server on that port; None for silence and for anybody else's."""
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port or self.port}/health", timeout=2) as r:
                body = json.load(r)
        except Exception:
            return None
        return body if body.get("instance") == self.layout.instance_id() else None

    def host(self) -> str:
        return self.layout.env.get("HOST") or ("0.0.0.0" if self.layout.prefs().get("lan") else "127.0.0.1")

    def choose_port(self) -> int:
        preferred, host = self._preferred(), self.host()
        others = [p for p in range(DEFAULT_PORT, DEFAULT_PORT + 20) if p != 8081]      # 8081 is the voice worker's
        for port in [preferred, *others]:
            if port_free(port, host):
                return port
        raise StartError(f"Port {preferred} and the next twenty are all in use by other programs. "
                         "Close one, or set PORT in the .env file.")

    def child_env(self) -> dict:
        layout = self.layout
        env = {**os.environ, "DATA_DIR": str(layout.data_dir), "PORT": str(self.port), "HOST": self.host(),
               "SLIPSTREAM_SHELL": "1", "PYTHONUNBUFFERED": "1"}
        if layout.installed:
            env.pop("PYTHONPATH", None), env.pop("PYTHONHOME", None)          # another Python's settings must not leak in
            env["PYTHONNOUSERSITE"] = "1"
            env["SLIPSTREAM_ENV_FILE"] = str(layout.env_file)
            env["PATH"] = str(layout.root / "runtime" / "bin") + os.pathsep + env.get("PATH", "")      # uv, for PC control
        return env

    def _spawn(self) -> subprocess.Popen:
        self.layout.data_dir.mkdir(parents=True, exist_ok=True)
        with open(self.layout.data_dir / "slipstream_app.out.log", "ab") as out, \
                open(self.layout.data_dir / "slipstream_app.err.log", "ab") as err:
            # python.exe, not pythonw: the firewall lets python.exe take the phone's connections
            return subprocess.Popen(self.command, cwd=self.layout.root / "backend", env=self.child_env(), creationflags=HIDDEN,
                                    stdin=subprocess.DEVNULL, stdout=out, stderr=err)

    def start(self, timeout: float = 120) -> None:
        """Adopt our server if it is already answering, otherwise start one and wait for /health."""
        with self.lock:
            self.stopping = False
            found = self.health()
            if found:
                self.pid = found.get("pid")
                return
            self.port = self.choose_port()
            try:
                self.proc = self._spawn()
            except OSError as exc:
                raise StartError(f"Slipstream's service could not be launched ({exc}). Run the installer again to repair.") from exc
            end = time.monotonic() + timeout
            while time.monotonic() < end and not self.stopping:
                if self.proc.poll() is not None:
                    raise StartError(f"Slipstream's service stopped while starting (code {self.proc.returncode}). "
                                     f"Details: {self.layout.data_dir / 'slipstream_app.err.log'}")
                found = self.health()
                if found:
                    self.pid = found.get("pid")
                    self.layout.save_prefs(port=self.port)        # the same port next time: a paired phone keeps working
                    return
                time.sleep(0.4)
            self._end()
            raise StartError(f"Slipstream's service did not answer within {int(timeout)} seconds. "
                             f"Details: {self.layout.data_dir / 'slipstream_app.err.log'}")

    def monitor(self, on_state=lambda state: None, delays=(2, 10, 60), interval: float = 2, hung_after: int = 15) -> None:
        """Watch until stop(). A dead or hung server is restarted with growing pauses; after the last one, "failed".
        Restarting repeats nothing irreversible: the backend never re-runs a task that had side effects."""
        left, misses, since = list(delays), 0, time.monotonic()
        while not self.stopping:
            time.sleep(interval)
            with self.lock:
                if self.stopping:
                    return
                exited = self.proc is not None and self.proc.poll() is not None
                if not exited:
                    if self.health():
                        misses = 0
                        continue
                    misses += 1
                    if misses < (hung_after if self.proc else 2):
                        continue
            if time.monotonic() - since > 600:          # it ran fine for a while: this is a new problem
                left = list(delays)
            on_state("down")
            while True:
                if not left:
                    on_state("failed")
                    return
                time.sleep(left.pop(0))
                with self.lock:
                    if self.stopping:
                        return
                    try:
                        self._end()
                        self.start()
                        break
                    except StartError:
                        pass
            misses, since = 0, time.monotonic()
            on_state("up")

    def _end(self, wait: float = 10) -> None:
        """Ask politely (so the browser and helpers close), then end that one process."""
        ours = self.health()
        if ours:
            try:
                self.request("/api/v1/desktop/shutdown", "POST")
            except Exception:
                pass
        if self.proc:
            try:
                self.proc.wait(wait if ours else 1)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(5)
        elif ours:                                                    # adopted: we only know it by its own answer
            end = time.monotonic() + wait
            while time.monotonic() < end and self.health():
                time.sleep(0.3)
            if self.health() and self.pid:
                try:
                    os.kill(self.pid, 9)
                except OSError:
                    pass
        self.proc = self.pid = None

    def stop(self) -> None:
        self.stopping = True
        with self.lock:
            self._end()

    def restart(self) -> None:
        with self.lock:
            self._end()
            self.start()
