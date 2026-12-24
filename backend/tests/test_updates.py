"""The updater, with GitHub and the installer file faked. That a real installer replaces a real app is checked by hand (docs/WINDOWS.md)."""
import asyncio
import hashlib
import json
import sys

import httpx
import pytest

from app import desktop_app, slipstream, updates
from app.config import settings

FILE = b"MZ" + b"installer" * 5000
SHA = hashlib.sha256(FILE).hexdigest()


def release(number, *, prerelease=False, draft=False, assets=None, digest=f"sha256:{SHA}"):
    tag = f"v{number}"
    names = assets if assets is not None else [f"Slipstream-Portable-{number}.zip", f"Slipstream-Setup-{number}.exe", "SHA256SUMS.txt"]
    return {"tag_name": tag, "prerelease": prerelease, "draft": draft, "body": f"Notes of {number}", "published_at": "2026-12-24T00:00:00Z",
            "assets": [{"name": n, "size": len(FILE), "digest": digest, "browser_download_url": updates.FILES + f"{tag}/{n}"} for n in names]}


@pytest.fixture
def github(monkeypatch, tmp_path):
    """A GitHub whose answers the test changes. Everything is kept in a temporary data folder."""
    class Fake:
        releases, sums, body, status = [release("1.0.0")], None, FILE, 200
        redirect = "https://release-assets.githubusercontent.com/file"
        asked = []

        def answer(self, request):
            url = str(request.url)
            self.asked.append(url)
            if url == updates.RELEASES:
                return httpx.Response(self.status, json=self.releases)
            if url.endswith("SHA256SUMS.txt"):
                number = url.split("/v")[-1].split("/")[0]
                return httpx.Response(200, text=self.sums if self.sums is not None else f"{SHA}  Slipstream-Setup-{number}.exe\n")
            if url.startswith(updates.FILES):
                return httpx.Response(302, headers={"location": self.redirect})
            return httpx.Response(200, stream=self.stream())

        def stream(self):
            body = self.body

            class Stream(httpx.AsyncByteStream):
                async def __aiter__(self):
                    yield body[:1000]
                    if body is FILE and fake.stall:
                        await asyncio.sleep(30)
                    if fake.broken:
                        raise httpx.ReadError("connection lost")
                    yield body[1000:]
            return Stream()
        stall = broken = False
    fake = Fake()
    fake.asked = []
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(desktop_app, "VERSION", "1.0.0")
    monkeypatch.setattr(updates, "_client", lambda: httpx.AsyncClient(transport=httpx.MockTransport(fake.answer)))
    monkeypatch.setattr(updates, "inspect", lambda path, number: False)
    monkeypatch.setattr(updates, "job", updates.Job())
    monkeypatch.setattr(updates, "kind", lambda: "installed")
    return fake


def fetch(github, *releases):
    """Check and download, as the two buttons do. Returns the page's state afterwards."""
    github.releases = list(releases)

    async def go():
        found = await updates.check()
        updates.job.start(found)
        await updates.job.task
    asyncio.run(go())
    return updates.state()


def test_versions_are_compared_as_numbers():
    assert updates.version("v1.10.0") > updates.version("1.9.9")
    assert [updates.version(t) for t in ("1.1.0-rc.1", "v1.1", "latest", "1.01.0", "١.0.0", "")] == [None] * 6


def test_no_update(github):
    asyncio.run(updates.check())
    s = updates.state()
    assert not s["available"] and s["latest"]["version"] == "1.0.0" and s["checked"]


def test_the_newest_stable_release_for_windows_wins(github):
    github.releases = [release("2.0.0", prerelease=True), release("3.0.0", draft=True), release("1.4.0-beta.1"), release("1.3.0", assets=["app.apk"]),
                       release("1.2.0"), release("1.10.0"), release("1.9.0")]
    assert asyncio.run(updates.check())["version"] == "1.10.0"
    s = updates.state()
    assert s["available"] and s["latest"]["notes"] == "Notes of 1.10.0"
    assert updates.pick(github.releases)["url"].endswith("/v1.10.0/Slipstream-Setup-1.10.0.exe")


def test_an_older_release_is_never_an_update(github, monkeypatch):
    monkeypatch.setattr(desktop_app, "VERSION", "1.2.0")
    github.releases = [release("1.1.9")]
    asyncio.run(updates.check())
    assert not updates.state()["available"]


@pytest.mark.parametrize("status,said", [(404, "not public"), (403, "limiting"), (500, "error (500)")])
def test_a_failed_check_says_why(github, status, said):
    github.status = status
    with pytest.raises(updates.UpdateError, match=None) as e:
        asyncio.run(updates.check())
    assert said in str(e.value)


def test_a_good_download_is_ready_to_install(github, tmp_path):
    s = fetch(github, release("1.0.1"))
    assert s["error"] == "" and s["ready"]["version"] == "1.0.1" and s["ready"]["signed"] is False
    assert updates.ready().read_bytes() == FILE and not list(tmp_path.rglob("*.part"))


@pytest.mark.parametrize("change,said", [
    ({"body": FILE[:-1] + b"X"}, "does not match its checksum"), ({"body": FILE[:3000]}, "interrupted"), ({"broken": True}, "interrupted"),
    ({"body": FILE + b"more"}, "larger than the release says"), ({"sums": "0" * 64 + "  Slipstream-Setup-1.0.1.exe\n"}, "two different checksums"),
    ({"redirect": "https://evil.test/file"}, "somewhere unexpected"),
    ({"redirect": "http://release-assets.githubusercontent.com/f"}, "somewhere unexpected")])
def test_a_bad_download_is_refused_and_deleted(github, tmp_path, change, said):
    for name, value in change.items():
        setattr(github, name, value)
    s = fetch(github, release("1.0.1"))
    assert said in s["error"] and s["ready"] is None and not list((tmp_path / "updates").glob("*"))
    assert not any("evil" in url for url in github.asked)


def test_a_release_without_a_checksum_or_from_elsewhere_is_refused(github):
    assert "no checksum" in fetch(github, release("1.0.1", digest=None, assets=["Slipstream-Setup-1.0.1.exe"]))["error"]
    other = release("1.0.1")
    other["assets"][1]["browser_download_url"] = "https://github.com/someone/else/releases/download/v1.0.1/Slipstream-Setup-1.0.1.exe"
    assert updates.pick([other]) is None


def test_a_file_that_is_not_our_installer_is_refused(github, monkeypatch, tmp_path):
    monkeypatch.undo()
    file = tmp_path / "x.exe"
    file.write_bytes(FILE)
    for info, sign in (({}, "NotSigned"), ({"product": "Other", "version": "1.0.1.0"}, "NotSigned"),
                       ({"product": "Slipstream", "version": "1.0.2.0"}, "NotSigned"),
                       ({"product": "Slipstream", "version": "1.0.1.0"}, "HashMismatch")):
        monkeypatch.setattr(updates, "file_info", lambda path, info=info: info)
        monkeypatch.setattr(updates, "signature", lambda path, sign=sign: (sign, ""))
        with pytest.raises(updates.UpdateError):
            updates.inspect(file, "1.0.1")
    monkeypatch.setattr(updates, "signature", lambda path: ("NotSigned", ""))
    monkeypatch.setattr(updates, "file_info", lambda path: {"product": "Slipstream", "version": "1.0.1.0"})
    monkeypatch.setattr(updates, "REPO_DIR", tmp_path)
    assert updates.inspect(file, "1.0.1") is False
    monkeypatch.setattr(updates, "file_info", lambda path: {"product": "Slipstream", "version": "2.0.0"})       # as Inno Setup writes it
    assert updates.inspect(file, "2.0.0") is False
    monkeypatch.setattr(updates, "file_info", lambda path: {"product": "Slipstream", "version": "1.0.1.0"})
    (tmp_path / "Slipstream.exe").write_bytes(b"MZ")                 # the app is signed: an unsigned update is not ours
    monkeypatch.setattr(updates, "signature", lambda path: ("Valid", "CN=us") if path.name == "Slipstream.exe" else ("NotSigned", ""))
    with pytest.raises(updates.UpdateError, match="publisher"):
        updates.inspect(file, "1.0.1")


def test_cancel_leaves_nothing_behind(github, tmp_path):
    github.stall = True

    async def go():
        github.releases = [release("1.0.1")]
        updates.job.start(await updates.check())
        while not updates.job.done:
            await asyncio.sleep(0.01)
        await updates.job.cancel()
    asyncio.run(go())
    s = updates.state()
    assert (s["stage"], s["error"], s["ready"]) == ("", "", None) and s["available"] and not list((tmp_path / "updates").glob("*"))


@pytest.fixture
def client(monkeypatch):
    from fastapi.testclient import TestClient

    from app.main import app
    monkeypatch.setenv("SLIPSTREAM_SHELL", "1")
    monkeypatch.setattr(slipstream, "running", lambda: True)
    slipstream.take_commands()
    return TestClient(app, base_url="http://127.0.0.1:8080", client=("127.0.0.1", 50000))


def test_nothing_is_installed_before_the_second_yes_and_the_file_is_checked_again(github, client):
    url = "/api/v1/desktop/update"
    assert client.post(f"{url}/install").status_code == 409                     # nothing downloaded
    fetch(github, release("1.0.1"))
    assert slipstream.take_commands() == [] and client.get(f"{url}/installer").status_code == 409        # downloaded is not agreed
    assert client.post(f"{url}/install").json()["installing"] is True
    assert slipstream.take_commands() == [{"cmd": "install_update"}]
    path = updates.ready()
    assert client.get(f"{url}/installer").json() == {"path": str(path)}
    path.write_bytes(b"MZ swapped")
    assert client.get(f"{url}/installer").status_code == 409 and not path.exists()
    client.post(f"{url}/failed")                                                # what the app says next must not hide it
    assert updates.state()["result"] == {"version": "1.0.1", "ok": False}


def test_only_this_computer_and_only_the_installed_app_may_update(github, monkeypatch, client):
    from fastapi.testclient import TestClient

    from app.main import app
    other = TestClient(app, base_url="http://127.0.0.1:8080", client=("192.0.2.10", 50000))
    assert {other.post(f"/api/v1/desktop/update/{p}").status_code for p in ("check", "download", "install")} == {403}
    asyncio.run(updates.check())
    monkeypatch.setattr(updates, "kind", lambda: "portable")
    assert client.post("/api/v1/desktop/update/download").status_code == 409


def test_after_the_restart_it_says_whether_the_update_worked_and_data_is_untouched(github, monkeypatch, tmp_path):
    (tmp_path / "keys.json").write_text("mine")
    fetch(github, release("1.0.1"))
    updates._save(installing="1.0.1")
    updates.finish()                                                            # still 1.0.0: it failed
    s = updates.state()
    assert s["result"] == {"version": "1.0.1", "ok": False} and s["ready"] and s["version"] == "1.0.0"      # and can be tried again
    updates._save(installing="1.0.1")
    monkeypatch.setattr(desktop_app, "VERSION", "1.0.1")
    updates.finish()
    s = updates.state()
    assert s["result"] == {"version": "1.0.1", "ok": True} and not s["available"] and not (tmp_path / "updates").exists()
    assert (tmp_path / "keys.json").read_text() == "mine"


@pytest.mark.skipif(sys.platform != "win32", reason="Windows version resources")
def test_windows_programs_say_what_they_are():
    info = updates.file_info(sys.base_prefix + r"\python.exe")
    assert info["product"] == "Python" and info["version"].startswith(f"{sys.version_info[0]}.{sys.version_info[1]}")
    assert json.dumps(updates.file_info(__file__)) == "{}"
