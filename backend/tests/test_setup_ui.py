"""First-run setup, the phone's setup, speech engines, devices and privacy in the built web app, against a real throwaway backend.
Set UI_SHOTS=folder to keep pictures of the screens."""
import os
import re
from pathlib import Path

import pytest
from test_web_ui import browser, card, page, pytestmark, server  # noqa: F401 - fixtures


def shot(pg, name):
    if os.getenv("UI_SHOTS"):
        pg.screenshot(path=str(Path(os.environ["UI_SHOTS"]) / f"{name}.png"))


def url(server, extra=""):
    import bench
    return f"http://127.0.0.1:{server.port}/app2/?token={bench.TOKEN}{extra}"


def got(server, path):
    return server.call("GET", path)[1]


def engine(name, state="not_installed", **more):
    return {"id": name.lower(), "name": name, "model": "m", "by": "b", "licence": "MIT", "languages": ["English"], "note": "", "size_mb": 100, "state": state,
            "problem": "", "verified": 0, "shared": False, "partial": False, "runtime": False, **more}


def engines(*rows, job=None, **more):
    idle = {"engine": "", "action": "", "running": False, "cancelled": False, "error": "", "stage": "", "text": "", "done": 0, "total": 0}
    return {"engines": list(rows), "job": {**idle, **(job or {})}, "selected": "moonshine", "fallback": True, "effective": "", "using": None,
            "runtime_mb": 400, "free_mb": 90000, **more}


SHELL = {"shell": True, "onboarded": False, "version": "1", "llm": [], "voice": False, "pc_control": "off", "lan": False, "lan_wanted": False,
         "autostart": {"supported": True, "enabled": False, "blocked": False}, "data_dir": "x"}


@pytest.fixture
def setup(server, browser):
    """The Windows app's first launch: only the app's own state is a stand-in."""
    server.call("PUT", "/api/v1/ui", {"onboarded": False, "setup_step": ""})
    server.call("PUT", "/api/v1/profile", {"name": "", "call_me": "", "pronouns": ""})
    state = dict(SHELL)
    pg = browser.new_page(viewport={"width": 1280, "height": 860})
    errors = []
    pg.on("pageerror", lambda e: errors.append(str(e)))

    def desktop(route):
        if route.request.method == "PUT":
            state.update(route.request.post_data_json)
        route.fulfill(json=state)
    pg.route("**/api/v1/desktop", desktop)
    pg.voice, pg.installs = {"v": engines(engine("Moonshine"), engine("Whisper"))}, []

    def install(route):                                                    # a test never downloads a model
        pg.installs.append(route.request.url.split("/engines/")[1])
        pg.voice["v"] = engines(engine("Moonshine"), engine("Whisper"), job={"engine": "whisper", "action": "install", "running": True, "text": "Downloading"})
        route.fulfill(status=202, json=pg.voice["v"])
    pg.route("**/api/v1/speech/engines", lambda route: route.fulfill(json=pg.voice["v"]))
    pg.route("**/api/v1/speech/engines/**", install)
    pg.state = state
    pg.goto(url(server))
    pg.get_by_role("heading", name="Welcome to Slipstream").wait_for()
    yield pg
    pg.close()
    assert not errors, errors


def forward(pg, heading):
    pg.get_by_role("button", name=re.compile("^(Get Started|Continue)$")).click()
    pg.get_by_role("heading", name=heading).wait_for()


def test_setup_from_start_to_finish_saves_the_profile_and_is_not_shown_again(server, setup):
    pg = setup
    shot(pg, "1-welcome")
    forward(pg, "Nice to meet you")
    pg.get_by_label("Your name").fill("Ada")
    assert not pg.get_by_text(re.compile("gender", re.I)).count()
    shot(pg, "2-profile")
    forward(pg, "Should Slipstream ask before it sends?")
    assert pg.get_by_label("Keep approval on").is_checked()
    shot(pg, "2b-approval")
    forward(pg, "Talk to Slipstream")
    assert pg.get_by_label("Download the voice model").is_checked() and pg.get_by_text("add a Sarvam key").count()
    pg.get_by_text("Say “Pilot” or “Hey Pilot”, or “Slipstream”").wait_for()
    shot(pg, "3-voice")
    assert pg.installs == []                                               # asked first
    pg.get_by_label("Assistant nickname").fill("Jarvis")                   # typed, and Save not pressed
    pg.get_by_label("Also answer to").uncheck()                            # and this must not throw it away
    pg.get_by_text("Saved. It works").wait_for()
    pg.get_by_label("Greeting").fill("Hello")
    forward(pg, "Connect the thinking part")
    assert got(server, "/api/v1/ui")["nickname"] == "Jarvis" and got(server, "/api/v1/ui")["greeting"] == "Hello"
    server.call("PUT", "/api/v1/ui", {"nickname": "Pilot", "greeting": "Hey", "wake_slipstream": True})
    assert pg.installs == ["whisper/install"] and got(server, "/api/v1/ui")["stt_engine"] == "whisper"
    shot(pg, "4-ai")
    forward(pg, "Permissions")
    pg.get_by_text("Controlling apps").wait_for()
    look = pg.get_by_label("Allow screen reading")
    assert not look.is_checked()                                           # pictures leave only after a yes
    look.check()
    pg.wait_for_timeout(300)
    assert got(server, "/api/v1/ui")["screen_reading"] == "on"
    server.call("PUT", "/api/v1/ui", {"screen_reading": ""})
    shot(pg, "5-permissions")
    forward(pg, "Slipstream is ready")
    pg.get_by_text("Slipstream calls you Ada.").wait_for()
    pg.get_by_text("Not connected").first.wait_for()                       # no AI service here, and it says so
    shot(pg, "6-ready")
    pg.get_by_role("button", name="Open Slipstream").click()
    pg.get_by_role("dialog").wait_for(state="detached")
    pg.wait_for_timeout(300)
    assert pg.state["onboarded"] is True and got(server, "/api/v1/profile")["name"] == "Ada"
    ui = got(server, "/api/v1/ui")
    assert ui["approve_messages"] is True and ui["gender"] == ""
    pg.reload()
    pg.get_by_label("Message").wait_for()
    pg.wait_for_timeout(800)
    assert not pg.get_by_role("dialog").count()


def test_setup_keeps_the_speech_service_when_that_was_chosen(server, setup):
    server.call("PUT", "/api/v1/ui", {"stt_engine": "cloud"})
    setup.voice["v"]["selected"] = "cloud"
    for heading in ("Nice to meet you", "Should Slipstream ask before it sends?", "Talk to Slipstream", "Connect the thinking part"):
        forward(setup, heading)
    chosen = got(server, "/api/v1/ui")["stt_engine"]
    server.call("PUT", "/api/v1/ui", {"stt_engine": "whisper"})
    assert setup.installs == ["whisper/install"] and chosen == "cloud"


def test_setup_downloads_nothing_when_the_voice_model_is_unticked(setup):
    for heading in ("Nice to meet you", "Should Slipstream ask before it sends?", "Talk to Slipstream"):
        forward(setup, heading)
    setup.get_by_label("Download the voice model").uncheck()
    forward(setup, "Connect the thinking part")
    assert setup.installs == []


@pytest.fixture
def approval(server):
    yield lambda: got(server, "/api/v1/ui")["approve_messages"]
    server.call("PUT", "/api/v1/ui", {"approve_messages": True})


def test_approval_can_be_turned_off_in_setup_and_stays_off(server, setup, approval):
    forward(setup, "Nice to meet you")
    forward(setup, "Should Slipstream ask before it sends?")
    setup.get_by_label("Turn approval off").check()
    assert approval() is True                                              # picked, not yet agreed to
    forward(setup, "Talk to Slipstream")
    assert approval() is False
    setup.reload()
    setup.get_by_role("button", name="Back").click()
    setup.wait_for_function("document.querySelectorAll('.approval input')[1]?.checked")


def test_skipping_setup_leaves_approval_on(server, setup, approval):
    forward(setup, "Nice to meet you")
    forward(setup, "Should Slipstream ask before it sends?")
    setup.get_by_label("Turn approval off").check()
    setup.get_by_role("button", name="Skip setup").click()
    setup.get_by_role("dialog").wait_for(state="detached")
    setup.wait_for_timeout(300)
    assert approval() is True and got(server, "/api/v1/ui")["onboarded"] is True


def test_running_setup_again_does_not_undo_an_earlier_choice(server, setup, approval):
    server.call("PUT", "/api/v1/ui", {"approve_messages": False})
    setup.reload()
    forward(setup, "Nice to meet you")
    forward(setup, "Should Slipstream ask before it sends?")
    setup.wait_for_function("document.querySelectorAll('.approval input')[1]?.checked")
    forward(setup, "Talk to Slipstream")
    assert approval() is False


def test_closing_half_way_comes_back_to_the_same_step_and_back_works(server, setup):
    forward(setup, "Nice to meet you")
    forward(setup, "Should Slipstream ask before it sends?")
    setup.reload()
    setup.get_by_role("heading", name="Should Slipstream ask before it sends?").wait_for()
    setup.get_by_role("button", name="Back").click()
    setup.get_by_role("heading", name="Nice to meet you").wait_for()


def test_a_step_saved_by_the_earlier_version_opens_its_new_place(server, setup):
    server.call("PUT", "/api/v1/ui", {"setup_step": "privacy"})
    setup.reload()
    setup.get_by_role("heading", name="Permissions").wait_for()


def test_skipping_ends_setup_and_settings_opens_it_again(server, setup):
    setup.get_by_role("button", name="Skip setup").click()
    setup.get_by_role("dialog").wait_for(state="detached")
    setup.evaluate("location.hash = 'settings/about'")
    setup.get_by_role("button", name="Run setup again").click()
    setup.get_by_role("heading", name="Welcome to Slipstream").wait_for()


def test_someone_already_set_up_is_not_asked(server, page):
    page.route("**/api/v1/desktop", lambda r: r.fulfill(json={**SHELL, "onboarded": True}))
    page.reload()
    page.get_by_label("Message").wait_for()
    page.wait_for_timeout(600)
    assert not page.get_by_role("dialog").count()


def test_engine_cards_follow_the_real_state_of_the_installer(server, page):
    now, posts = {"v": engines(engine("Moonshine"), engine("Whisper"))}, []
    page.route("**/api/v1/speech/engines", lambda r: r.fulfill(json=now["v"]))
    page.route("**/api/v1/speech/engines/**", lambda r: (posts.append((r.request.url.split("engines/")[1], r.request.post_data)), r.fulfill(status=202, json={"ok": True})))
    page.evaluate("location.hash = 'settings/voice/recognition'")
    one = page.get_by_role("article", name="Moonshine")
    one.get_by_text("Not installed").wait_for()
    one.get_by_role("button", name="Install", exact=True).click()
    now["v"] = engines(engine("Moonshine"), engine("Whisper"), job={"engine": "moonshine", "action": "install", "running": True, "stage": "model", "text": "Downloading", "done": 50e6, "total": 200e6})
    one.get_by_text("Downloading: 50 MB of 200 MB").wait_for()
    assert one.get_by_role("progressbar").get_attribute("aria-valuenow") == "50000000"
    assert page.get_by_role("article", name="Whisper").get_by_role("button", name="Install").is_disabled()       # one at a time
    shot(page, "engine-installing")
    one.get_by_role("button", name="Cancel").click()
    now["v"] = engines(engine("Moonshine", partial=True), engine("Whisper"), job={"engine": "moonshine", "action": "install", "cancelled": True})
    one.get_by_role("button", name="Continue installing").wait_for()
    now["v"] = engines(engine("Moonshine", "broken", problem="a file is damaged"), engine("Whisper"), job={"engine": "moonshine", "action": "install", "error": "a file is damaged"})
    one.get_by_role("alert").filter(has_text="a file is damaged").wait_for()
    one.get_by_role("button", name="Retry").wait_for()
    one.get_by_role("button", name="Repair").click()
    now["v"] = engines(engine("Moonshine", "installed"), engine("Whisper", "installed"), effective="moonshine")
    one.get_by_role("button", name="Uninstall").click()
    one.get_by_role("button", name="Whisper, on this PC").click()           # the engine in use: say what replaces it
    page.wait_for_timeout(200)
    assert [p[0] for p in posts] == ["moonshine/install", "cancel", "moonshine/repair", "moonshine/uninstall"]
    assert '"then":"whisper"' in posts[-1][1]


def test_an_active_fallback_is_said(server, page):
    state = engines(engine("Moonshine", "installed"), engine("Whisper", "installed"), effective="moonshine", using={"engine": "whisper", "model": "m", "note": "It would not load."})
    page.route("**/api/v1/speech/engines", lambda r: r.fulfill(json=state))
    page.evaluate("location.hash = 'settings/voice/recognition'")
    page.get_by_role("alert").filter(has_text="Fallback is active").wait_for()


def test_the_sidebar_reaches_every_page_and_stop_all_stays_in_view(server, page):
    for name, hash_ in (("Chats", "chats"), ("Automations", "automations"), ("Devices", "devices"), ("Insights", "insights"), ("Settings", "settings")):
        page.get_by_role("button", name=name, exact=True).first.click()
        page.wait_for_function("h => location.hash.slice(1) === h", arg=hash_)
        shot(page, f"page-{hash_}")
    page.set_viewport_size({"width": 1024, "height": 520})
    assert page.get_by_role("button", name="Stop all").evaluate("e => { const b = e.getBoundingClientRect(); return b.top >= 0 && b.bottom <= innerHeight; }")


@pytest.mark.parametrize("width,height", [(390, 844), (1280, 800)])
def test_the_new_pages_do_not_scroll_sideways(server, page, width, height):
    page.set_viewport_size({"width": width, "height": height})
    for name in ("chats", "automations", "devices", "profile", "settings", "settings/approval", "settings/voice", "settings/voice/recognition", "settings/appearance/theme",
                 "settings/devices", "settings/assistant/wake", "settings/privacy/data", "settings/profile"):
        page.evaluate("h => location.hash = h", name)
        page.wait_for_timeout(500)
        shot(page, f"{width}-{name.replace('/', '-')}")
        assert page.evaluate("document.documentElement.scrollWidth - innerWidth") <= 1, name
        assert page.evaluate("(() => { const m = document.querySelector('main.scroll'); return m.scrollWidth - m.clientWidth; })()") <= 1, name


def test_settings_picked_here_are_still_there_after_a_reload(server, page):
    page.evaluate("location.hash = 'settings/assistant/answers'")
    page.get_by_label("Response style").select_option("short")
    page.get_by_role("button", name="Back to Assistant").click()
    page.get_by_role("button", name="Wake phrase").click()
    page.get_by_label("Listen for the wake phrase").uncheck()
    page.wait_for_timeout(400)
    page.reload()
    page.wait_for_function("[...document.querySelectorAll('.settings label')].find(l => l.innerText.startsWith('Listen for'))?.querySelector('input').checked === false")
    page.get_by_role("button", name="Back to Assistant").click()
    page.get_by_role("button", name=re.compile("Response style.*Short")).wait_for()
    assert got(server, "/api/v1/voice/wake")["hands_free"] is False
    server.call("PUT", "/api/v1/ui", {"reply_style": "balanced", "wake_enabled": True})


def test_a_name_that_is_heard_differently_can_be_taught(server, page):
    page.add_init_script("navigator.mediaDevices.getUserMedia = async () => { const c = new AudioContext(), d = c.createMediaStreamDestination(); return d.stream; }")
    page.route("**/api/v1/voice/transcribe", lambda r: r.fulfill(json={"text": "Hey Hebrew.", "known": False, "spelling": "hebrew"}))
    page.evaluate("location.hash = 'settings/assistant/wake'")
    page.reload()
    page.get_by_role("button", name="Test my name").click()
    page.get_by_role("button", name="Done speaking").click()
    page.get_by_role("button", name="Answer to “hebrew” too").click()
    page.get_by_text("Slipstream answers to that").wait_for()
    shot(page, "wake-taught")
    assert got(server, "/api/v1/ui")["wake_heard"] == "hebrew"
    page.get_by_role("button", name="Forget").click()
    page.get_by_text("Taught by you").wait_for(state="detached")
    assert got(server, "/api/v1/ui")["wake_heard"] == ""


def test_privacy_shows_what_was_decided_and_a_blocked_microphone(server, page):
    approval = card(server, "Send “hello” to Mira?")
    server.call("POST", f"/api/v1/approvals/{approval}/decision", {"approved": False})
    page.route("**/api/v1/desktop/permissions", lambda r: r.fulfill(json={"permissions": [
        {"id": "microphone", "name": "Microphone", "state": "blocked", "why": "To hear you.", "asked_by": "Windows", "can_open": True}]}))
    page.evaluate("location.hash = 'settings/privacy/permissions'")
    page.get_by_text("Blocked in Windows").wait_for()
    page.get_by_role("button", name="Open Windows settings").wait_for()
    page.get_by_role("button", name="Back to Privacy and data").click()
    page.get_by_role("button", name="Recent sensitive actions").click()
    page.get_by_text("Send “hello” to Mira?").wait_for()
    page.get_by_text("You said no").first.wait_for()


def test_a_paired_phone_can_be_disconnected_and_the_main_code_cannot(server, page):
    """The screen's side; that access really ends is in test_pairing.py."""
    row = {"ip": "192.168.1.7", "first_seen": 1.0, "last_seen": 2.0, "requests": 3, "active": False, "you": False}
    rows, posts = [{**row, "id": "c_a", "label": "Pixel", "access": "own"}, {**row, "id": "c_b", "label": "Old laptop", "access": "main"}], []

    def cut(route):
        posts.append(route.request.url.rsplit("/api/v1/", 1)[1])
        rows[0]["access"] = "ended"
        route.fulfill(json={"clients": rows})
    page.route("**/api/v1/clients", lambda r: r.fulfill(json={"clients": rows, "token_set": True, "owner": True}))
    page.route("**/api/v1/clients/*/disconnect", cut)
    page.evaluate("location.hash = 'devices'")
    page.get_by_role("button", name="Disconnect Pixel").click()
    assert posts == [] and not page.get_by_role("button", name="Disconnect Old laptop").count()
    page.get_by_role("button", name="Yes, disconnect").click()
    page.locator(".devrow").filter(has_text="· disconnected").wait_for()
    assert posts == ["clients/c_a/disconnect"]


PHONE = """(() => { window.asked = []; window.allowed = %s;
  window.SlipstreamNative = { status: () => JSON.stringify({hands: false, notifications: false}), permissions: () => JSON.stringify(window.allowed),
    askPermission: (id) => { window.asked.push(id); window.allowed[id] = window.answer || 'granted'; }, openAppSettings: () => window.asked.push('settings'),
    openAccessibility() {}, openNotificationAccess() {}, syncNow() {}, openSettings() {}, bubbleState: () => '{}',
    startListening() {}, stopListening: () => window.__native.transcript(JSON.stringify({text: 'open YouTube', model: 'test'})) }; })()"""


@pytest.fixture
def phone(server, browser):
    server.call("PUT", "/api/v1/ui", {"onboarded": True, "setup_step": ""})          # the computer finished its own setup long ago
    pages = []

    def opened(allowed="{microphone: 'ask', notifications: 'ask'}", known=False):
        ctx = browser.new_context(viewport={"width": 390, "height": 844}, has_touch=True, is_mobile=True)
        if known:
            ctx.add_init_script("localStorage.getItem('slipstream.client') || localStorage.setItem('slipstream.client', 'old1')")
        ctx.add_init_script(PHONE % allowed)
        pg = ctx.new_page()
        pg.goto(url(server, "&native=1"))
        pages.append(ctx)
        return pg
    yield opened
    for ctx in pages:
        ctx.close()


def test_a_new_phone_is_guided_to_its_first_spoken_request(phone):
    pg = phone()
    pg.get_by_role("heading", name="Welcome to Slipstream").wait_for()
    shot(pg, "phone-1")
    pg.get_by_role("button", name="Get Started").click()
    pg.get_by_role("button", name="Continue").click()
    pg.get_by_role("heading", name="What this phone allows").wait_for()
    assert pg.evaluate("asked") == []                                     # nothing is asked before the user presses Allow
    shot(pg, "phone-2")
    pg.get_by_role("button", name="Allow", exact=True).first.click()
    pg.get_by_text("Allowed", exact=True).wait_for()
    assert pg.evaluate("asked") == ["microphone"]
    pg.reload()                                                            # closed half way
    pg.get_by_role("heading", name="What this phone allows").wait_for()
    pg.get_by_role("button", name="Continue").click()
    pg.get_by_role("button", name="Test speech recognition").click()
    pg.get_by_role("button", name="Done speaking").click()
    pg.get_by_role("button", name="Do it: “open YouTube”").wait_for()
    shot(pg, "phone-3")
    sent = []                                                              # not run: on Linux it waits for a phone, and asks about it over later tests
    pg.route("**/api/v1/tasks", lambda r: sent.append(r.request.post_data_json["instruction"]) if r.request.method == "POST" else r.continue_())
    pg.get_by_role("button", name="Do it: “open YouTube”").click()
    pg.get_by_role("dialog").wait_for(state="detached")
    pg.get_by_text("open YouTube").first.wait_for()
    assert sent == ["open YouTube"]
    pg.reload()
    pg.get_by_label("Message").wait_for()
    pg.wait_for_timeout(600)
    assert not pg.get_by_role("dialog").count()


def test_a_refused_permission_says_how_to_undo_it(phone):
    pg = phone("{microphone: 'blocked', notifications: 'granted'}")
    pg.get_by_role("button", name="Get Started").click()
    pg.get_by_role("button", name="Continue").click()
    pg.get_by_text("Android won’t ask again").wait_for()
    pg.get_by_role("button", name="Open settings").click()
    assert pg.evaluate("asked") == ["settings"]


@pytest.mark.parametrize("allowed,known", [("{microphone: 'ask'}", True), ("{microphone: 'granted'}", False)])
def test_a_phone_that_was_used_before_is_not_asked(phone, allowed, known):
    pg = phone(allowed, known)
    pg.get_by_label("Message").wait_for()
    pg.wait_for_timeout(800)
    assert not pg.get_by_role("dialog").count()


def test_a_disconnected_phone_is_told_what_to_do(phone):
    pg = phone(known=True)
    pg.route("**/api/v1/**", lambda r: r.fulfill(status=401, json={"detail": "no"}))
    pg.reload()
    pg.get_by_role("heading", name="This phone is not connected").wait_for()


def test_a_slow_save_does_not_undo_the_next_change(server, page):
    held = []
    page.route("**/api/v1/ui", lambda r: held.append(r) if r.request.method == "PUT" else r.continue_())
    page.evaluate("location.hash = 'settings/assistant/answers'")
    page.get_by_label("Response style").select_option("short")
    page.get_by_label("Preferred language").select_option("hi")
    page.wait_for_timeout(200)
    held[0].fulfill(json={"reply_style": "short", "language": "auto"})             # the server had not seen the second change yet
    page.wait_for_timeout(200)
    assert page.get_by_label("Preferred language").input_value() == "hi"
    held[1].fulfill(status=500, json={"detail": "no"})                             # and a failed save goes back, alone
    page.get_by_text("Couldn’t save").wait_for()
    assert (page.get_by_label("Response style").input_value(), page.get_by_label("Preferred language").input_value()) == ("short", "auto")


# ---- Settings: a list, then one setting at a time -----------------------------------------------------------------
def head(page):
    return page.locator(".settings h1").inner_text()


def test_every_setting_opens_alone_and_leads_back(server, page):
    page.get_by_role("button", name="Settings", exact=True).first.click()
    page.locator(".settings .setrow").first.wait_for()
    assert not page.locator(".settings").locator("input:not([type=search]), select, [role=radio]").count()        # a list, no controls
    shot(page, "settings-list")
    seen = 0
    for name in page.locator(".setrow strong").all_inner_texts():
        page.locator(".setrow", has=page.get_by_text(name, exact=True)).click()
        page.wait_for_function("n => document.querySelector('.settings h1').innerText === n", arg=name)
        shot(page, f"settings-{name.replace(' ', '-').lower()}")
        for inner in page.locator(".setrow strong").all_inner_texts():
            page.locator(".setrow", has=page.get_by_text(inner, exact=True)).click()
            page.wait_for_function("n => document.querySelector('.settings h1').innerText === n", arg=inner)
            page.wait_for_timeout(150)
            assert len(page.locator(".settings").inner_text()) > len(inner) + 40, inner         # never an empty screen
            shot(page, f"settings-{name.replace(' ', '-').lower()}-{inner.replace(' ', '-').lower()}")
            page.get_by_role("button", name=f"Back to {name}").click()
            page.wait_for_function("n => document.querySelector('.settings h1').innerText === n", arg=name)
            seen += 1
        page.get_by_role("button", name="Back to Settings").click()
        page.wait_for_function("document.querySelector('.settings h1').innerText === 'Settings'")
        seen += 1
    assert seen == 10 + 2 + 3 + 4 + 4 + 5 + 2


def test_approval_is_changed_on_its_own_screen_and_kept(server, page, approval):
    page.evaluate("location.hash = 'settings'")
    page.get_by_role("button", name=re.compile("^Message approval.*On")).click()
    assert page.get_by_label("Keep approval on").is_checked()
    page.get_by_text("still asks before payments, deletions").wait_for()
    page.get_by_label("Turn approval off").check()
    page.locator(".settings .keypill", has_text="Off").wait_for()
    page.wait_for_timeout(300)
    assert approval() is False
    page.reload()
    page.wait_for_function("document.querySelectorAll('.approval input')[1]?.checked")
    page.get_by_role("button", name="Back to Settings").click()
    page.get_by_role("button", name=re.compile("^Message approval.*Off")).wait_for()


def test_a_save_that_fails_is_said_and_shows_what_is_still_true(server, page):
    page.route("**/api/v1/ui", lambda r: r.fulfill(status=500, json={"detail": "no"}) if r.request.method == "PUT" else r.continue_())
    page.evaluate("location.hash = 'settings/approval'")
    page.get_by_label("Turn approval off").click()
    page.get_by_role("alert").filter(has_text="Couldn’t save").wait_for()
    assert page.get_by_label("Keep approval on").is_checked()


def test_a_late_answer_does_not_undo_a_choice(server, page, approval):
    """Opening the page asks for the settings; an answer from before the click must not show the old value again."""
    page.evaluate("location.hash = 'settings/approval'")
    old, held = got(server, "/api/v1/ui"), []

    def ui(route):
        if route.request.method == "GET" and page.first:
            page.first = False
            route.fulfill(json=old)
        elif route.request.method == "GET":
            held.append(route)
        else:
            route.continue_()
    page.first = True
    page.route("**/api/v1/ui", ui)
    page.reload()
    page.get_by_label("Turn approval off").check()
    page.wait_for_timeout(500)
    for route in held:
        route.fulfill(json=old)
    page.wait_for_timeout(300)
    assert page.get_by_label("Turn approval off").is_checked() and approval() is False


def test_settings_work_with_the_keyboard_alone(server, page):
    server.call("PUT", "/api/v1/ui", {"theme": "light"})
    page.evaluate("location.hash = 'settings/appearance'")
    page.reload()
    page.get_by_role("button", name=re.compile("^Theme.*Light")).focus()                      # its value shows once it is loaded
    page.keyboard.press("Enter")
    page.wait_for_function("document.activeElement.innerText === 'Theme' && document.activeElement.tagName === 'H1'")
    page.keyboard.press("Tab")
    assert page.evaluate("document.activeElement.innerText") == "Light"
    page.keyboard.press("ArrowRight")
    page.wait_for_function("document.documentElement.dataset.theme === 'dark' && document.activeElement.innerText === 'Dark' && document.activeElement.ariaChecked === 'true'")
    page.keyboard.press("Shift+Tab")
    assert page.evaluate("document.activeElement.getAttribute('aria-label')") == "Back to Appearance"
    page.keyboard.press("Enter")
    page.wait_for_function("document.activeElement.dataset.id === 'theme'")                    # back where you were
    page.wait_for_timeout(1000)                                                                # the save itself
    assert got(server, "/api/v1/ui")["theme"] == "dark"
    server.call("PUT", "/api/v1/ui", {"theme": "system"})


def test_the_browsers_back_steps_out_of_a_setting(server, page):
    page.evaluate("location.hash = 'settings'")
    page.get_by_role("button", name=re.compile("^Voice and audio")).click()
    page.get_by_role("button", name=re.compile("^Microphone")).click()
    page.go_back()
    page.wait_for_function("document.querySelector('.settings h1').innerText === 'Voice and audio'")
    page.evaluate("(() => { const b = document.querySelector('.back'); b.click(); b.click(); })()")      # a double click is one step
    page.wait_for_function("document.querySelector('.settings h1')?.innerText === 'Settings'")
    page.wait_for_timeout(300)
    assert head(page) == "Settings"


def test_an_old_or_wrong_settings_address_is_not_a_dead_end(server, page):
    for address, title in (("settings/nothing", "Settings"), ("settings/voice/nothing", "Voice and audio"), ("you", "AI and models")):
        page.evaluate("h => location.hash = h", address)
        page.wait_for_function("t => document.querySelector('.settings h1')?.innerText === t", arg=title)


def test_the_profile_is_edited_in_settings_and_shown_everywhere(server, page):
    server.call("PUT", "/api/v1/profile", {"name": "Ada", "call_me": "", "work": ""})
    page.evaluate("location.hash = 'settings/profile'")
    page.reload()
    page.wait_for_function("document.querySelector('.settings .aboutform input')?.value === 'Ada'")
    page.get_by_label("What should I call you?").fill("Countess")
    page.get_by_role("button", name="Save profile").click()
    page.locator(".profilename", has_text="Countess").wait_for()                                # the sidebar too
    saved = got(server, "/api/v1/profile")
    assert (saved["name"], saved["call_me"], saved["work"]) == ("Ada", "Countess", "")          # the rest may stay empty
    server.call("PUT", "/api/v1/profile", {"name": "", "call_me": ""})
