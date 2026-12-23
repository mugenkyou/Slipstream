"""The built web app in a real (headless) browser against a throwaway backend with no AI key.

Skipped when `web/dist` is missing (`cd web && npm run build`) or Chromium is not installed."""
import json
import sqlite3
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
pytestmark = pytest.mark.skipif(not (ROOT / "web" / "dist" / "index.html").exists(), reason="web/dist is not built")
sys.path.insert(0, str(ROOT / "benchmarks"))


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    import bench
    folder = tmp_path_factory.mktemp("webui")
    srv = bench.Server(str(folder), model=False)
    srv.start()
    srv.db = folder
    yield srv
    srv.proc.terminate()
    srv.proc.wait(20)


@pytest.fixture(scope="module")
def browser():
    sync_api = pytest.importorskip("playwright.sync_api")
    with sync_api.sync_playwright() as p:
        try:
            chromium = p.chromium.launch()
        except Exception as e:  # noqa: BLE001
            pytest.skip(f"no Chromium: {e}")
        yield chromium
        chromium.close()


@pytest.fixture
def page(server, browser):
    import bench
    server.call("PUT", "/api/v1/ui", {"onboarded": True})
    pg = browser.new_page(viewport={"width": 1280, "height": 800})
    errors = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.goto(f"http://127.0.0.1:{server.port}/app2/?token={bench.TOKEN}")
    pg.get_by_label("Message").wait_for()
    yield pg
    pg.close()
    assert not errors, errors


def card(server, title="Send “see you” to Ravi?"):
    """A waiting approval, written the way the backend stores one."""
    row = {"id": f"appr_{time.time_ns()}", "task_id": "task_ui", "kind": "approval", "action_type": "message.send", "risk": "medium",
           "title": title, "target": "Ravi", "payload": json.dumps({"message": "see you"}), "options": "[]", "status": "pending",
           "created_at": time.time(), "expires_at": time.time() + 600}
    con = sqlite3.connect(next(Path(server.db).rglob("*.db")))
    with con:
        names = [c[1] for c in con.execute("PRAGMA table_info(approvals)")]
        keep = {k: v for k, v in row.items() if k in names}
        con.execute(f"INSERT INTO approvals ({','.join(keep)}) VALUES ({','.join('?' * len(keep))})", list(keep.values()))
    con.close()
    return row["id"]


def status_of(server, approval_id):
    con = sqlite3.connect(next(Path(server.db).rglob("*.db")))
    row = con.execute("SELECT status FROM approvals WHERE id = ?", [approval_id]).fetchone()
    con.close()
    return row[0]


def test_first_launch_shows_setup_and_finishing_it_opens_the_app(server, browser):
    import bench
    server.call("PUT", "/api/v1/ui", {"onboarded": False})
    pg = browser.new_page()
    pg.goto(f"http://127.0.0.1:{server.port}/app2/?token={bench.TOKEN}")
    pg.get_by_role("heading", name="Welcome to Slipstream").wait_for()
    pg.keyboard.press("Escape")
    pg.get_by_role("heading", name="Welcome to Slipstream").wait_for(state="detached")
    pg.reload()
    pg.get_by_label("Message").wait_for()
    assert not pg.get_by_role("heading", name="Welcome to Slipstream").count()
    pg.close()


def test_sending_a_message_shows_it_and_an_honest_reply_without_ai(page):
    page.get_by_label("Message").fill("write me a poem about rain")
    page.get_by_label("Message").press("Enter")
    page.get_by_text("write me a poem about rain").first.wait_for()
    page.get_by_text("AI service", exact=False).first.wait_for()


def test_navigation_changes_the_screen_and_the_address(page):
    for name in ("Today", "Activity", "Memory", "Settings"):
        page.get_by_role("button", name=name, exact=True).first.click()
        page.wait_for_function("name => location.hash.includes(name)", arg=name.lower())


def test_declining_a_card_rejects_it_and_escape_does_not(server, page):
    approval = card(server)
    page.goto(page.url.split("#")[0] + "#activity")
    dialog = page.get_by_role("alertdialog")
    dialog.wait_for()
    page.keyboard.press("Escape")
    page.keyboard.press("Escape")
    assert dialog.is_visible() and status_of(server, approval) == "pending"
    dialog.get_by_role("button", name="Decline").click()
    dialog.wait_for(state="detached")
    assert status_of(server, approval) != "pending"


def test_stop_all_declines_a_waiting_card(server, page):
    approval = card(server, "Delete 3 files?")
    page.goto(page.url.split("#")[0] + "#activity")
    page.get_by_role("alertdialog").get_by_role("button", name="Stop", exact=False).click()
    page.get_by_role("alertdialog").wait_for(state="detached")
    assert status_of(server, approval) != "pending"


def test_a_failing_server_is_explained_not_blank(page):
    page.route("**/api/v1/**", lambda route: route.fulfill(status=500, body="boom"))
    page.get_by_role("button", name="Today", exact=True).first.click()
    page.get_by_role("alert").filter(has_text="load").first.wait_for()


@pytest.mark.parametrize("width,height", [(390, 844), (1920, 1080)])
def test_no_page_scrolls_sideways(page, width, height):
    page.set_viewport_size({"width": width, "height": height})
    for name in ("", "today", "activity", "memory", "settings/ai", "settings/advanced/engines"):
        page.evaluate("h => location.hash = h", name)
        page.wait_for_timeout(250)
        assert page.evaluate("document.documentElement.scrollWidth - innerWidth") <= 1, name


@pytest.fixture
def bar(server, browser):
    """The PC bar with no microphone: tests hand it recordings through heardClip()."""
    import bench
    pg = browser.new_page(viewport={"width": 420, "height": 300})
    errors = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.goto(f"http://127.0.0.1:{server.port}/overlay?device=desktop&token={bench.TOKEN}")
    pg.wait_for_function("lookSeq >= 0")
    pg.evaluate("""() => { window.posts = []; window.turns = []; window.spoken = [];
        window.realTurn = runTurn; runTurn = async (x) => { turns.push(x instanceof Blob ? "audio" : x.text); };
        speakReply = async (t) => { spoken.push(t); };
        sendClip = async (b, mode) => { posts.push(mode); return window.reply; };
        handsFree = true; micOn = true; }""")
    yield pg
    pg.close()
    assert not errors, errors


CLIP = "async (reply) => { window.reply = reply; const at = performance.now(); await heardClip(new Blob(['x']), isMeant({at})); return [posts, turns, spoken]; }"


def test_the_bar_drops_room_talk_and_runs_what_follows_the_phrase(bar):
    assert bar.evaluate(CLIP, {"wake": "ignored", "text": ""}) == [["idle"], [], []]
    assert bar.evaluate(CLIP, {"wake": "command", "text": "open Chrome"}) == [["idle", "idle"], ["open Chrome"], []]


def test_the_bar_says_yes_then_takes_one_sentence_until_the_window_closes(bar):
    assert bar.evaluate(CLIP, {"wake": "listen", "text": ""})[2] == ["Yes?"]
    assert bar.evaluate(CLIP, {})[1] == ["audio"]                       # inside the window: no phrase needed
    bar.evaluate("awakeUntil = performance.now() - 1")
    assert bar.evaluate(CLIP, {"wake": "ignored"}) == [["idle", "idle"], ["audio"], ["Yes?"]]


def test_without_the_voice_add_on_the_bar_sends_nothing_it_was_not_given(bar):
    bar.evaluate("handsFree = false")
    assert bar.evaluate(CLIP, {}) == [[], [], []] and bar.evaluate("micOn") is False


def test_the_blue_light_follows_the_server_and_never_sticks(bar):
    lit = lambda: bar.evaluate("document.body.dataset.looking === 'true'")                                  # noqa: E731
    shadow = lambda: bar.evaluate("getComputedStyle(document.querySelector('#island')).boxShadow")          # noqa: E731
    size = lambda: bar.evaluate("JSON.stringify(document.querySelector('#island').getBoundingClientRect())")  # noqa: E731
    bar.route("**/api/v1/agents/load*", lambda r: r.fulfill(json={"looking": bar.now}))
    bar.now = {"active": True, "seq": 500}
    before = size()
    bar.wait_for_function("document.body.dataset.looking === 'true'")
    bar.wait_for_timeout(350)
    assert "56, 198, 255" in shadow() and size() == before              # the ring, and the bar did not move
    bar.evaluate("setLooking({active: false, seq: 499})")               # late news about an earlier look
    bar.wait_for_timeout(500)
    assert lit()
    bar.now = {"active": False, "seq": 501}
    bar.wait_for_function("document.body.dataset.looking === 'false'")
    for mood in ("listening", "thinking", "speaking"):
        bar.evaluate("(m) => status('x', m)", mood)
        assert not lit()
    bar.now = {"active": True, "seq": 502}
    bar.wait_for_function("document.body.dataset.looking === 'true'")
    bar.unroute("**/api/v1/agents/load*")
    bar.route("**/api/v1/agents/load*", lambda r: r.abort())             # the server is gone: nobody could switch it off
    bar.wait_for_function("document.body.dataset.looking === 'false'")


def test_the_nickname_is_changed_in_settings_and_a_bad_one_is_refused(server, page):
    import bench
    page.goto(f"http://127.0.0.1:{server.port}/app2/?token={bench.TOKEN}#settings/voice/wake")
    page.reload()                                                       # only the #part changed: load it afresh
    field = page.get_by_label("Assistant nickname")
    field.wait_for()
    assert field.input_value() == "Pilot"
    field.fill("x9")
    page.get_by_role("button", name="Save", exact=True).click()
    page.get_by_role("alert").wait_for()
    field.fill("Jarvis")
    assert "“Hey Jarvis”" in page.locator("main.scroll").inner_text()
    page.get_by_role("button", name="Save", exact=True).click()
    page.get_by_text("Saved. It works").wait_for()
    page.reload()
    page.wait_for_function("document.querySelector('#nickname')?.value === 'Jarvis'")
    server.call("PUT", "/api/v1/ui", {"nickname": "Pilot"})


@pytest.fixture(scope="module")
def microphone(browser, tmp_path_factory):
    """A browser whose microphone hears one second of sound, then silence, over and over."""
    import math
    import struct
    import wave
    path = tmp_path_factory.mktemp("mic") / "mic.wav"
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(b"".join(struct.pack("<h", int(9000 * math.sin(i * .17) * (0.5 + 0.5 * math.sin(i * .002))) if i < 16000 else 0)
                               for i in range(48000)))
    b = browser.browser_type.launch(args=["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream",
                                          f"--use-file-for-fake-audio-capture={path}", "--autoplay-policy=no-user-gesture-required"])
    yield b
    b.close()


@pytest.mark.parametrize("surface", ["bar", "talk"])
@pytest.mark.parametrize("reply,hands_free,asked,stopped", [
    ({"wake": "ignored", "text": ""}, True, [], 0), ({"wake": "command", "text": "open Chrome"}, True, ["open Chrome"], 0),
    ({"wake": "stop", "text": "stop", "addressed": True}, True, [], 1), ({"wake": "stop", "text": "stop", "addressed": False}, True, [], 0),
    ({}, False, [], 0)])
def test_an_open_microphone_acts_only_on_what_is_meant_for_it(server, microphone, surface, reply, hands_free, asked, stopped):
    import bench
    server.call("PUT", "/api/v1/ui", {"onboarded": True})
    pg = microphone.new_page(viewport={"width": 1280, "height": 800})
    modes, tasks, stops = [], [], []

    def hear(route):
        body = route.request.post_data_buffer or b""
        modes.append("idle" if b"\r\n\r\nidle\r\n" in body else "open")
        route.fulfill(json=reply if modes[-1] == "idle" and modes.count("idle") == 1 else {"wake": "ignored", "text": ""})

    def ask(route):
        if route.request.method != "POST":
            return route.continue_()
        tasks.append(route.request.post_data_json["instruction"])
        route.fulfill(status=201, json={"id": "t1", "status": "COMPLETED", "session_id": "s", "result": {"spoken": "Done.", "outcome": "done"}})
    pg.route("**/api/v1/voice/wake*", lambda r: r.fulfill(json={"nickname": "Pilot", "phrase": "Hey Pilot", "hands_free": hands_free, "window_s": -5}))
    pg.route("**/api/v1/voice/transcribe*", hear)
    pg.route("**/api/v1/tasks", ask)
    pg.route("**/api/v1/stop*", lambda r: (stops.append(1), r.fulfill(json={"stopped": True})))
    if surface == "bar":
        pg.goto(f"http://127.0.0.1:{server.port}/overlay?device=desktop&token={bench.TOKEN}")
        pg.wait_for_function("lookSeq >= 0")
        pg.evaluate("toggleCall(false)")
    else:
        server.call("PUT", "/api/v1/slipstream", {"visible": False})
        pg.goto(f"http://127.0.0.1:{server.port}/app2/?token={bench.TOKEN}")
        pg.get_by_label("Message").wait_for()
        pg.get_by_role("button", name="Microphone", exact=True).click()
    pg.wait_for_timeout(5500)
    pg.close()
    assert "open" not in modes and bool(modes) is hands_free, modes                    # nothing is sent without the local check
    assert (tasks, len(stops)) == (asked, stopped)
