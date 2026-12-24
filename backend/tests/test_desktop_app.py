"""The Windows desktop app: start, readiness, failure, crash recovery, one instance, ports, quit, sign-in startup,
first run, saved keys, and what an upgrade or uninstall may touch.

The backend is stood in for by a few lines of HTTP server, so these run on every OS without the real service."""
import json
import socket
import sys
import types
import threading
import time
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "desktop"))

import service  # noqa: E402
from app import desktop_app, keystore, slipstream  # noqa: E402
from app.config import settings  # noqa: E402

FAKE = r'''
import hashlib, json, os, sys, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
ident = hashlib.sha256(os.path.normcase(os.path.realpath(os.environ["DATA_DIR"])).encode()).hexdigest()[:16]
class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def reply(self, body):
        data = json.dumps(body).encode()
        self.send_response(200); self.send_header("content-length", str(len(data))); self.end_headers(); self.wfile.write(data)
    def do_GET(self):
        self.reply({"ok": True, "instance": ident, "pid": os.getpid(), "host": os.environ["HOST"]})
    def do_POST(self):
        self.reply({"ok": True}); threading.Thread(target=self.server.shutdown).start()
ThreadingHTTPServer(("127.0.0.1", int(os.environ["PORT"])), H).serve_forever()
'''


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def make(tmp_path):
    (tmp_path / "backend").mkdir()
    script = tmp_path / "fake.py"
    script.write_text(FAKE)
    made = []

    def build(command=None, **env):
        layout = service.Layout(tmp_path, {"LOCALAPPDATA": str(tmp_path / "local"), "PORT": str(free_port()), **env})
        b = service.Backend(layout, command=command or [sys.executable, str(script)])
        made.append(b)
        return b

    yield build
    for b in made:
        b.stop()


def test_start_waits_for_health_and_quit_ends_only_its_own_process(make):
    other = __import__("subprocess").Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        b = make()
        b.start(timeout=20)
        proc = b.proc
        assert b.health()["pid"] == b.pid and proc.poll() is None
        assert b.layout.prefs()["port"] == b.port              # kept for next time, so a paired phone keeps working
        b.stop()
        assert proc.poll() == 0 and b.health() is None          # it shut down by itself when asked
        assert other.poll() is None
    finally:
        other.kill()


def test_a_second_start_adopts_the_running_server_instead_of_starting_another(make):
    first = make()
    first.start(timeout=20)
    second = make(PORT=str(first.port))
    second.start(timeout=20)
    assert second.proc is None and second.pid == first.pid
    second.stop()
    assert first.proc.wait(10) == 0                              # an adopted one can still be quit


def test_a_service_that_exits_or_never_answers_is_reported(make):
    with pytest.raises(service.StartError, match="stopped while starting"):
        make([sys.executable, "-c", "raise SystemExit(3)"]).start(timeout=20)
    with pytest.raises(service.StartError, match="did not answer"):
        hung = make([sys.executable, "-c", "import time; time.sleep(60)"])
        hung.start(timeout=1)
    assert hung.proc is None


def test_somebody_elses_server_on_the_port_is_never_adopted(make):
    with socket.socket() as taken:
        taken.bind(("127.0.0.1", 0))
        taken.listen()
        b = make(PORT=str(taken.getsockname()[1]))
        assert b.health() is None
        b.start(timeout=20)
        assert b.port != taken.getsockname()[1] and b.health()


def watch(b, **kw):
    states = []
    thread = threading.Thread(target=b.monitor, args=(states.append,), kwargs={"interval": 0.1, **kw}, daemon=True)
    thread.start()
    return states, thread


def until(check, seconds=20):
    end = time.monotonic() + seconds
    while not check():
        assert time.monotonic() < end, "timed out"
        time.sleep(0.05)


def test_a_crashed_service_is_started_again(make):
    b = make()
    b.start(timeout=20)
    states, thread = watch(b, delays=(0.1,))
    old = b.proc
    old.kill()
    until(lambda: states == ["down", "up"])
    assert b.proc is not old and b.health()
    b.stop()
    thread.join(5)
    assert not thread.is_alive()


def test_a_service_that_keeps_crashing_is_given_up_on(make):
    b = make()
    b.start(timeout=20)
    b.command = [sys.executable, "-c", "raise SystemExit(1)"]
    states, thread = watch(b, delays=(0.1, 0.1))
    b.proc.kill()
    thread.join(20)
    assert states == ["down", "failed"]


def test_the_phone_is_off_on_a_new_pc_and_kept_for_someone_who_already_used_slipstream(make, tmp_path):
    new = make()
    new.layout.first_run_prefs()
    assert new.layout.prefs() == {"lan": False} and new.host() == "127.0.0.1"
    (tmp_path / "old" / "equal_companion.db").parent.mkdir()
    (tmp_path / "old" / "equal_companion.db").write_bytes(b"x")
    old = make(DATA_DIR=str(tmp_path / "old"))
    old.layout.first_run_prefs()
    assert old.host() == "0.0.0.0"
    assert make(HOST="10.0.0.5").host() == "10.0.0.5"            # a HOST the user wrote wins


def test_an_installed_copy_keeps_user_data_outside_the_program_folder(tmp_path):
    root = tmp_path / "Programs" / "Slipstream"
    (root / "runtime" / "python").mkdir(parents=True)
    (root / "runtime" / "python" / "python.exe").write_bytes(b"")
    layout = service.Layout(root, {"LOCALAPPDATA": str(tmp_path)})
    assert layout.installed and layout.data_dir == tmp_path / "Slipstream" / "data"
    assert root not in layout.data_dir.parents and root not in layout.env_file.parents
    iss = (ROOT / "installer" / "slipstream.iss").read_text(encoding="utf-8")
    deleted = iss.split("[InstallDelete]")[1].split("[Files]")[0] + iss.split("[UninstallDelete]")[1].split("[Code]")[0]
    assert "localappdata" not in deleted                          # upgrades and uninstalls only clear program folders
    assert "MB_DEFBUTTON2" in iss and "not UninstallSilent" in iss      # deleting data is asked, and No is the default


@pytest.mark.skipif(sys.platform != "win32", reason="the bar's window is Windows")
def test_a_closed_bar_is_not_given_a_new_window_which_blocked_quitting(monkeypatch):
    monkeypatch.setitem(sys.modules, "webview", types.ModuleType("webview"))      # only the desktop environment has it
    import the_slipstream

    class Form:
        IsHandleCreated = False

        @property
        def Handle(self):
            pytest.fail("reading Handle on a closed form makes a new window")

    class Window:
        native, title = Form(), "Slipstream test window that is closed"

    assert the_slipstream._hwnd(Window()) == 0


def test_every_part_says_the_same_version():
    import json
    web = json.loads((ROOT / "web" / "package.json").read_text(encoding="utf-8"))["version"]
    assert web == desktop_app.VERSION
    assert (ROOT / "docs" / "releases" / f"v{web}.md").is_file()      # the release workflow publishes these notes


def test_app_and_backend_agree_on_who_they_are(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    layout = service.Layout(ROOT, {"DATA_DIR": str(tmp_path)})
    assert layout.instance_id() == desktop_app.instance_id()


@pytest.mark.skipif(sys.platform != "win32", reason="named mutexes are Windows")
def test_only_one_app_at_a_time():
    import shell
    name = f"Local\\SlipstreamTest-{uuid.uuid4().hex}"
    assert not shell.running(name)
    assert shell.claim(name) and not shell.claim(name) and shell.running(name)


@pytest.mark.skipif(sys.platform != "win32", reason="the desktop app is Windows")
def test_a_quit_that_hangs_still_ends_and_a_quit_that_fails_says_so(monkeypatch, make):
    import shell
    ended, stopped = [], []
    monkeypatch.setattr(shell.os, "_exit", ended.append)
    monkeypatch.setattr(shell.faulthandler, "dump_traceback", lambda f: None)
    app = shell.App(make().layout, True)
    monkeypatch.setattr(app.backend, "stop", lambda: stopped.append(True))
    app.force_quit(after=0)
    assert ended == [1] and stopped

    monkeypatch.setattr(shell, "signal", lambda name: None)
    monkeypatch.setattr(shell.time, "sleep", lambda s: None)
    monkeypatch.setattr(shell, "running", lambda name: True)
    assert shell.main(["--quit"]) == 1                             # the installer stops instead of replacing files in use
    iss = (ROOT / "installer" / "slipstream.iss").read_text(encoding="utf-8")
    assert iss.count("if not QuitSlipstream then") == 2            # install and uninstall


@pytest.mark.skipif(sys.platform != "win32", reason="the Windows registry")
def test_startup_is_written_only_on_request_and_a_windows_off_switch_is_respected(monkeypatch):
    import winreg
    base = rf"Software\SlipstreamTest-{uuid.uuid4().hex}"
    monkeypatch.setattr(desktop_app, "RUN_KEY", base + r"\Run")
    monkeypatch.setattr(desktop_app, "APPROVED_KEY", base + r"\Approved")
    try:
        assert desktop_app.autostart() == {"supported": True, "enabled": False, "blocked": False}
        assert desktop_app.set_autostart(True)["enabled"]
        assert "--background" in desktop_app._read(desktop_app.RUN_KEY)
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, desktop_app.APPROVED_KEY) as k:      # what Task Manager writes
            winreg.SetValueEx(k, "Slipstream", 0, winreg.REG_BINARY, bytes([3]) + bytes(11))
        for _ in range(2):                                            # looking never switches it back on
            assert desktop_app.autostart() == {"supported": True, "enabled": False, "blocked": True}
        assert desktop_app.set_autostart(True)["enabled"]             # the user's own switch does
        assert not desktop_app.set_autostart(False)["enabled"] and desktop_app._read(desktop_app.RUN_KEY) is None
    finally:
        for sub in (r"\Run", r"\Approved", ""):
            try:
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, base + sub)
            except OSError:
                pass


@pytest.fixture
def client(monkeypatch, tmp_path):
    from app.main import app
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(settings, "app_token", "")
    monkeypatch.setenv("SLIPSTREAM_SHELL", "1")
    slipstream.take_commands()
    return TestClient(app, base_url="http://localhost", client=("127.0.0.1", 50000))


def test_first_run_then_returning_user(client):
    assert client.get("/api/v1/desktop").json()["onboarded"] is False
    assert client.put("/api/v1/desktop", json={"onboarded": True}).json()["onboarded"] is True
    assert client.get("/api/v1/desktop").json()["onboarded"] is True
    health = client.get("/health").json()
    assert health["app"] == "slipstream" and health["instance"] == desktop_app.instance_id()


def test_phone_access_restarts_the_service_and_quit_reaches_the_app(client, monkeypatch):
    monkeypatch.setattr(settings, "host", "127.0.0.1")
    client.put("/api/v1/desktop", json={"lan": True})
    assert desktop_app.prefs()["lan"] is True
    assert client.post("/api/v1/desktop/command", json={"cmd": "quit"}).status_code == 200
    assert client.post("/api/v1/desktop/command", json={"cmd": "format"}).status_code == 422
    assert slipstream.take_commands() == [{"cmd": "restart"}, {"cmd": "quit"}]


def test_only_this_computers_own_pages_may_change_the_app(client):
    from app.main import app
    phone = TestClient(app, base_url="http://192.168.1.5", client=("192.168.1.9", 50000))
    assert phone.get("/api/v1/desktop").status_code == 403
    assert phone.post("/api/v1/desktop/shutdown").status_code == 403
    assert client.put("/api/v1/desktop", json={"autostart": True}, headers={"origin": "https://evil.example"}).status_code == 403


def test_shutdown_asks_the_server_to_exit(client, monkeypatch):
    server = type("S", (), {"should_exit": False})()
    monkeypatch.setattr(desktop_app, "server", server)
    assert client.post("/api/v1/desktop/shutdown").json() == {"ok": True}
    assert server.should_exit


def test_the_backend_never_starts_a_second_bar_under_the_app(monkeypatch):
    monkeypatch.setenv("SLIPSTREAM_SHELL", "1")
    monkeypatch.setattr(slipstream.subprocess, "Popen", lambda *a, **k: pytest.fail("started a second bar"))
    monkeypatch.setattr(slipstream, "_last_seen", None)
    monkeypatch.setattr(slipstream, "_launch", None)
    slipstream.set_visible(True)


@pytest.mark.skipif(sys.platform != "win32", reason="Windows Data Protection")
def test_saved_keys_are_encrypted_and_an_older_plain_file_still_loads(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    keystore._save_file({"TAVILY_API_KEY": "tvly-secret-123456"})
    assert "tvly-secret" not in (tmp_path / "keys.json").read_text()
    assert keystore._load_file() == {"TAVILY_API_KEY": "tvly-secret-123456"}
    (tmp_path / "keys.json").write_text(json.dumps({"TAVILY_API_KEY": "old-plain"}))
    assert keystore._load_file() == {"TAVILY_API_KEY": "old-plain"}


# ---- the bar and the window -----------------------------------------------------------------------------------------------
def test_the_bar_waits_for_setup_but_one_click_opens_it_before_that(client, monkeypatch):
    from app import db
    db.execute("DELETE FROM app_settings WHERE key = 'slipstream_visible'")
    monkeypatch.setattr(slipstream, "available", lambda: True)
    beat = lambda: client.post("/api/v1/slipstream/heartbeat").json()["visible"]                # noqa: E731  what the bar is told
    assert beat() is False and client.get("/api/v1/slipstream").json()["visible"] is False     # the switch says the same
    assert client.put("/api/v1/slipstream", json={"visible": True}).status_code == 200
    assert beat() is True                                          # setup is still unfinished
    db.execute("DELETE FROM app_settings WHERE key = 'slipstream_visible'")
    client.put("/api/v1/desktop", json={"onboarded": True})
    assert beat() is True                                          # finished: it comes with the app


def test_asking_for_a_bar_that_is_not_running_says_so_and_is_logged(client, monkeypatch, caplog):
    monkeypatch.setattr(slipstream, "available", lambda: True)
    monkeypatch.setattr(slipstream, "_last_seen", None)
    monkeypatch.setattr(slipstream, "_launch", None)
    answer = client.put("/api/v1/slipstream", json={"visible": True})
    assert answer.status_code == 503 and "tray" in answer.json()["detail"]
    assert "not running" in caplog.text


class FakeWindow:
    """A pywebview window: events that take handlers, and a record of what was called."""
    def __init__(self):
        self.calls, self.title, self.slipstream_hwnd, self.native = [], "Slipstream", 0, types.SimpleNamespace(IsHandleCreated=False)
        self.events = types.SimpleNamespace(closing=Handlers(), minimized=Handlers(), shown=Handlers())

    def __getattr__(self, name):
        return lambda *a, **k: self.calls.append(name)


class Handlers(list):
    def __iadd__(self, handler):
        self.append(handler)
        return self


@pytest.fixture
def app(monkeypatch, make):
    monkeypatch.setitem(sys.modules, "webview", types.ModuleType("webview"))
    import shell
    made = shell.App(make().layout, False)
    made.webview = types.SimpleNamespace(create_window=lambda *a, **k: FakeWindow(), screens=[], windows=[])
    made.splash, made.watching = FakeWindow(), True
    monkeypatch.setattr(made, "load_bar_module", lambda: None)
    return made


@pytest.mark.skipif(sys.platform != "win32", reason="the desktop app is Windows")
def test_minimise_is_left_to_windows_and_close_hides_to_the_tray(app, monkeypatch):
    def broken(bar):
        raise RuntimeError("no bar")
    monkeypatch.setattr(app, "start_bar", broken)                  # and the app still opens without its bar
    app.open_windows()
    assert app.main.events.minimized == []                          # hiding here took the taskbar button away
    assert [handler() for handler in app.main.events.closing] == [False] and app.main.calls == ["hide"]
    app.show_main()
    assert app.main.calls == ["hide", "show"]                       # the same window again


@pytest.mark.skipif(sys.platform != "win32", reason="the bar's window is Windows")
def test_a_window_error_does_not_end_the_loop_that_shows_the_bar(app, monkeypatch, capsys):
    import io
    import the_slipstream as bar

    class Stop(BaseException):
        pass
    tries = []

    def sync(visible):
        tries.append(visible)
        raise RuntimeError("window is gone")

    def sleep(seconds):
        if len(tries) == 3:
            raise Stop
    api = types.SimpleNamespace(_sync_visibility=sync, apply_settings=lambda body: None, win=None, visible=False)
    monkeypatch.setattr(bar.urllib.request, "urlopen", lambda *a, **k: io.BytesIO(b'{"visible": true}'))
    monkeypatch.setattr(bar.time, "sleep", sleep)
    with pytest.raises(Stop):
        bar._follow_visibility(api)
    assert tries == [True] * 3 and capsys.readouterr().out.count("window is gone") == 1        # logged once, not every second


@pytest.mark.skipif(sys.platform != "win32", reason="the desktop app is Windows")
@pytest.mark.parametrize("keep", [True, False])
def test_closing_the_window_takes_the_island_along_only_when_asked_to(app, monkeypatch, keep):
    monkeypatch.setattr(app, "start_bar", lambda bar: None)
    app.open_windows()
    app.keep_island = keep
    app.main.events.closing[0]()
    assert app.background is (not keep)                             # background: nothing of ours on the desktop
    app.show_main()
    assert app.background is False and app.quitting is False


@pytest.mark.skipif(sys.platform != "win32", reason="the bar's window is Windows")
def test_the_island_setting_is_kept_and_reaches_the_app():
    from app import slipstream
    assert slipstream.desktop_settings()["keep_island"] is True     # nothing chosen: as it always was
    slipstream.set_flag("keep_island", False)
    assert slipstream.desktop_settings()["keep_island"] is False
    slipstream.set_flag("keep_island", True)
