"""One-click speech engines: desktop/voice/install.py, backend/app/speech_engines.py and engines.py.

Everything happens in a temporary folder with small invented files and a web server on this computer: the real models are
never touched and nothing is downloaded from the internet."""
import hashlib
import http.server
import json
import shutil
import sys
import threading
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import engines, main, speech_engines, ui_prefs, voice, wake_ear

VOICE = Path(__file__).resolve().parents[2] / "desktop" / "voice"
sys.path.insert(0, str(VOICE))
import install  # noqa: E402

FILES = {"a.bin": b"a" * 300_000, "b.json": b"{}"}


REAL_RUNTIME = install.install_runtime


@pytest.fixture
def site():
    """The official address, as this test wants it to behave."""
    class Handler(http.server.BaseHTTPRequestHandler):
        served, content, cut, status = [], dict(FILES), {}, 200

        def do_GET(self):
            name = self.path.strip("/")
            body, start = Handler.content[name], 0
            if ranged := self.headers.get("Range"):
                start = int(ranged[6:-1])
            Handler.served.append((name, start))
            if Handler.status != 200:
                return self.send_error(Handler.status)
            self.send_response(206 if start else 200)
            self.send_header("Content-Length", str(len(body) - start))
            self.end_headers()
            self.wfile.write(body[start:Handler.cut.pop(name, None)])

        def log_message(self, *args):
            pass
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    Handler.url = f"http://127.0.0.1:{server.server_port}/"
    yield Handler
    server.shutdown()


@pytest.fixture
def pc(monkeypatch, tmp_path, site):
    """A PC with nothing installed. The Python environment and the listening test are replaced; the rest is real."""
    files = [{"name": n, "size": len(b), "sha256": hashlib.sha256(b).hexdigest()} for n, b in FILES.items()]
    reg = {n: {"name": n.title(), "model": "m", "by": "x", "licence": "MIT", "languages": ["English"], "note": "", "package": f"{n}_pkg",
               "url": site.url, "folder": n, "files": files} for n in ("moonshine", "whisper")}
    reg["whisper"]["shared"] = "shared-whisper"
    monkeypatch.setenv("SLIPSTREAM_VOICE_HOME", str(tmp_path / "voice"))
    monkeypatch.setenv("HF_HUB_CACHE", str(tmp_path / "hub"))
    monkeypatch.setattr(speech_engines, "registry", lambda: reg)

    def runtime():
        python = speech_engines.venv_python()
        python.parent.mkdir(parents=True, exist_ok=True)
        python.write_bytes(b"")
        site_packages = python.parents[1] / ("Lib" if sys.platform == "win32" else "lib/python3.11") / "site-packages"
        for name in reg:
            (site_packages / f"{name}_pkg").mkdir(parents=True, exist_ok=True)
        speech_engines.note("runtime", lock=speech_engines.lock_id(), ours=True)
    monkeypatch.setattr(install, "install_runtime", runtime)
    monkeypatch.setattr(install, "try_it", lambda name: None)
    monkeypatch.setattr(install, "say", lambda **m: None)
    return tmp_path


def state(name="moonshine"):
    return speech_engines.state(name)["state"]


def test_an_install_ends_as_installed_and_only_then(pc, monkeypatch, site):
    assert state() == "not_installed" and speech_engines.installed() == []
    seen = []
    monkeypatch.setattr(install, "try_it", lambda name: seen.append(state(name)))
    install.install("moonshine")
    assert seen == ["broken"]                                                  # during its own test it does not count yet
    assert state() == "installed" and speech_engines.installed() == ["moonshine"] and state("whisper") == "not_installed"
    install.install("whisper")
    assert speech_engines.installed() == ["moonshine", "whisper"]


def test_a_failed_download_is_not_installed_and_retry_goes_on(pc, site):
    site.cut["a.bin"] = 200_000
    with pytest.raises(install.Failed, match="Retry"):
        install.install("moonshine")
    assert state() == "broken" and speech_engines.installed() == []
    install.install("moonshine")
    assert [s for s in site.served if s[0] == "a.bin"] == [("a.bin", 0), ("a.bin", 200_000)]
    assert state() == "installed"
    assert not list((pc / "voice").rglob("*.part"))


def test_a_server_that_refuses_is_a_plain_message(pc, site):
    site.status = 503
    with pytest.raises(install.Failed, match="internet connection"):
        install.install("moonshine")
    assert state() == "broken"


def test_a_wrong_file_is_deleted_and_never_used(pc, site):
    site.content["a.bin"] = b"x" * 300_000                                     # the right size, the wrong content
    with pytest.raises(install.Failed, match="checksum"):
        install.install("moonshine")
    folder = speech_engines.own_folder("moonshine")
    assert not (folder / "a.bin").exists() and not (folder / "a.bin.part").exists() and state() == "broken"


def test_a_model_that_cannot_read_the_clip_is_not_installed(pc, monkeypatch):
    def fail(name):
        raise install.Failed("It could not read the test recording.")
    monkeypatch.setattr(install, "try_it", fail)
    with pytest.raises(install.Failed):
        install.install("moonshine")
    assert speech_engines.state("moonshine")["problem"] == "It could not read the test recording."


def test_a_lost_model_file_is_noticed_and_repair_fetches_only_that_one(pc, site):
    install.install("moonshine")
    (speech_engines.own_folder("moonshine") / "b.json").unlink()
    assert state() == "broken" and "missing" in speech_engines.state("moonshine")["problem"]
    site.served.clear()
    install.install("moonshine", repair=True)
    assert site.served == [("b.json", 0)] and state() == "installed"


def test_verify_finds_damage_that_keeps_the_size(pc):
    install.install("moonshine")
    install.verify("moonshine")
    (speech_engines.own_folder("moonshine") / "a.bin").write_bytes(b"z" * 300_000)
    with pytest.raises(install.Failed, match="damaged"):
        install.verify("moonshine")
    assert state() == "broken"


def test_a_model_that_was_here_before_is_found_and_left_alone(pc, site):
    install.install_runtime()
    shared = pc / "hub" / "shared-whisper"
    shared.mkdir(parents=True)
    for name, body in FILES.items():
        (shared / name).write_bytes(body)
    assert state("whisper") == "installed" and speech_engines.state("whisper")["shared"]
    install.install("whisper")
    assert site.served == []                                                   # nothing to download
    install.uninstall("whisper")
    assert state("whisper") == "not_installed" and complete(shared)            # another program may use it
    install.install("whisper")
    assert state("whisper") == "installed"


def complete(folder):
    return {p.name: p.read_bytes() for p in folder.iterdir()} == FILES


def test_uninstall_keeps_the_other_engine_and_what_it_did_not_make(pc):
    install.install("moonshine")
    install.install("whisper")
    (pc / "voice" / "models" / "mine.txt").write_text("keep")
    install.uninstall("moonshine")
    assert state() == "not_installed" and state("whisper") == "installed"
    install.uninstall("whisper")                                               # the last one takes our runtime with it
    assert not (pc / "voice" / ".venv").exists() and (pc / "voice" / "models" / "mine.txt").exists()


def test_a_runtime_made_by_someone_else_is_kept(pc):
    install.install_runtime()
    speech_engines.note("runtime", ours=None)
    install.install("moonshine")
    install.uninstall("moonshine")
    assert (pc / "voice" / ".venv").exists()


def test_a_runtime_without_pip_is_made_again(pc, monkeypatch):
    """Slipstream closed while it was being created: python is there, pip is not."""
    import subprocess
    home = pc / "voice" / ".venv"
    subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(home)], check=True)
    speech_engines.note("runtime", ours=True)
    ran = []
    monkeypatch.setattr(install, "run", lambda command, *a: ran.append(command))
    REAL_RUNTIME()
    assert "--clear" in ran[0] and "pip" in ran[1] and speech_engines.notes()["runtime"]["ours"] is True


def test_a_half_made_runtime_is_never_used(pc):
    install.install("moonshine")
    speech_engines.unfinished().touch()
    assert not speech_engines.runtime_ready() and not wake_ear.installed() and state() == "broken"


def test_newer_packages_are_offered_as_an_update(pc, monkeypatch):
    install.install("moonshine")
    monkeypatch.setattr(speech_engines, "lock_id", lambda: "newer")
    assert state() == "update" and speech_engines.installed() == ["moonshine"]          # it keeps working until then
    install.install("moonshine")
    assert state() == "installed"


def test_a_full_disk_is_said_before_anything_is_downloaded(pc, monkeypatch, site):
    monkeypatch.setattr(shutil, "disk_usage", lambda p: type("U", (), {"free": 50 << 20}))
    with pytest.raises(install.Failed, match="free space"):
        install.install("moonshine")
    assert site.served == [] and state() == "not_installed"


def test_every_real_file_and_package_is_pinned():
    real = json.loads((VOICE / "engines.json").read_text(encoding="utf-8"))
    for engine in real.values():
        assert engine["url"].startswith(("https://download.moonshine.ai/", "https://huggingface.co/Systran/"))
        assert all(len(f["sha256"]) == 64 and f["size"] > 0 and "/" not in f["name"] for f in engine["files"])
    lock = (VOICE / "requirements.lock").read_text(encoding="utf-8")
    names = [line for line in lock.splitlines() if line and not line.startswith(("#", " "))]
    assert len(names) > 30 and all("==" in n for n in names) and lock.count("--hash=sha256:") >= len(names)
    assert "://" not in "".join(names)


# ---- the routes ---------------------------------------------------------------------------------------------------------------
@pytest.fixture
def api(pc, monkeypatch):
    monkeypatch.setattr(main.settings, "app_token", "t", raising=False)
    monkeypatch.setattr(engines, "job", engines.Job())
    before = ui_prefs.get()
    with TestClient(main.app, base_url="http://localhost", client=("127.0.0.1", 5000), headers={"X-Equal-Token": "t"}) as c:
        yield c
    ui_prefs.save({k: before[k] for k in ("stt_engine", "stt_fallback")})


def fake_installer(monkeypatch, tmp_path, code):
    script = tmp_path / "fake_install.py"
    script.write_text("import json, os, sys, time\ndef say(**m): print(json.dumps(m), flush=True)\n" + code)
    monkeypatch.setattr(engines, "SCRIPT", script)


def wait(api, until=lambda j: not j["running"]):
    for _ in range(100):
        j = api.get("/api/v1/speech/engines").json()["job"]
        if until(j):
            return j
        time.sleep(0.1)
    raise AssertionError(j)


def test_the_page_gets_progress_the_log_and_the_reason(api, monkeypatch, tmp_path):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-secret")
    fake_installer(monkeypatch, tmp_path, "say(log=' '.join(sys.argv[1:]) + str(os.getenv('OPENAI_API_KEY')))\n"
                   "say(stage='model', text='Downloading', done=5, total=10)\ntime.sleep(0.6)\nsay(error='No space')\nsys.exit(1)")
    assert api.post("/api/v1/speech/engines/moonshine/install").status_code == 202
    j = wait(api, lambda j: j["stage"] == "model")
    assert (j["running"], j["done"], j["total"]) == (True, 5, 10)
    assert api.post("/api/v1/speech/engines/whisper/install").status_code == 409           # one at a time
    assert wait(api)["error"] == "No space"
    assert api.get("/api/v1/speech/engines/log").json()["log"] == ["install moonshineNone"]        # and it never sees a key


def test_cancel_stops_the_installer_at_once(api, monkeypatch, tmp_path):
    fake_installer(monkeypatch, tmp_path, f"say(stage='model', text='x', done=1, total=2)\ntime.sleep(3)\nopen({str(tmp_path / 'went_on')!r}, 'w')")
    api.post("/api/v1/speech/engines/moonshine/install")
    wait(api, lambda j: j["stage"] == "model")
    j = api.post("/api/v1/speech/engines/cancel").json()["job"]
    assert (j["running"], j["cancelled"], j["error"]) == (False, True, "")
    time.sleep(3)
    assert not (tmp_path / "went_on").exists()


def test_a_restart_goes_on_with_the_download_and_cancel_does_not(api, monkeypatch, tmp_path):
    ran = tmp_path / "ran"
    fake_installer(monkeypatch, tmp_path, f"open({str(ran)!r}, 'a').write('x')\nsay(stage='model', text='x', done=1, total=2)\ntime.sleep(20)")
    api.post("/api/v1/speech/engines/whisper/install")
    wait(api, lambda j: j["stage"] == "model")
    call = api.portal.call
    call(engines.job.cancel, True)                                              # Slipstream closes
    assert not engines.job.running
    call(engines.resume)
    wait(api, lambda j: j["running"] and j["stage"] == "model")
    assert engines.job.engine == "whisper" and ran.read_text() == "xx"
    api.post("/api/v1/speech/engines/cancel")                                   # the user stops it
    call(engines.resume)
    assert not engines.job.running and ran.read_text() == "xx"


def test_only_known_engines_and_actions_and_only_from_this_computer(api, monkeypatch, tmp_path):
    fake_installer(monkeypatch, tmp_path, "say(ok=True)")
    assert api.post("/api/v1/speech/engines/..%5Cevil/install").status_code == 404
    assert api.post("/api/v1/speech/engines/moonshine/format").status_code == 422
    assert api.get("/api/v1/speech/engines", headers={"X-Equal-Token": "wrong"}).status_code == 401
    phone = TestClient(main.app, base_url="http://192.168.1.5:8080", client=("192.168.1.9", 5000), headers={"X-Equal-Token": "t"})
    assert phone.post("/api/v1/speech/engines/moonshine/install").status_code == 403


def test_removing_the_engine_in_use_asks_what_to_use_instead(api, monkeypatch, tmp_path):
    install.install("moonshine")
    fake_installer(monkeypatch, tmp_path, "say(ok=True)")
    ui_prefs.save({"stt_engine": "moonshine"})
    url = "/api/v1/speech/engines/moonshine/uninstall"
    assert api.post(url).status_code == 409 and ui_prefs.get()["stt_engine"] == "moonshine"
    assert api.post(url, json={"then": "whisper"}).status_code == 409                       # that one is not installed
    assert api.post(url, json={"then": "cloud"}).status_code == 202 and ui_prefs.get()["stt_engine"] == "cloud"
    wait(api)


def test_what_runs_now_is_said_truthfully(pc, monkeypatch):
    monkeypatch.setattr(voice, "configured", lambda: True)
    ui_prefs.save({"stt_engine": "moonshine", "stt_fallback": True})
    assert engines.effective() == "cloud"                                      # never installed: the speech service, and the page says so
    install.install("whisper")
    assert engines.effective() == "whisper"
    ui_prefs.save({"stt_fallback": False})
    assert engines.effective() == ""                                           # not the other engine, and never the cloud
    ui_prefs.save({"stt_engine": "cloud"})
    assert engines.effective() == "cloud"
    ui_prefs.save({"stt_engine": "moonshine", "stt_fallback": True})


def test_a_lost_model_never_sends_the_recording_to_the_cloud(api, monkeypatch):
    monkeypatch.setattr(voice, "configured", lambda: True)

    async def cloud(*a, **k):
        raise AssertionError("sent to the speech service")
    monkeypatch.setattr(voice, "transcribe", cloud)

    async def hear(*a, **k):
        raise wake_ear.Unavailable("Moonshine is not installed.")
    monkeypatch.setattr(wake_ear.ear, "hear", hear)
    install.install("moonshine")
    shutil.rmtree(speech_engines.own_folder("moonshine"))
    ui_prefs.save({"stt_engine": "moonshine"})
    r = api.post("/api/v1/voice/transcribe", files={"audio": ("s.wav", b"RIFFx", "audio/wav")}, headers={"X-Equal-Surface": "slipstream"})
    assert r.status_code == 503 and "not installed" in r.json()["detail"]
