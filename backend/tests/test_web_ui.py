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
    pg.get_by_role("heading", name="Meet Slipstream").wait_for()
    pg.keyboard.press("Escape")
    pg.get_by_role("heading", name="Meet Slipstream").wait_for(state="detached")
    pg.reload()
    pg.get_by_label("Message").wait_for()
    assert not pg.get_by_role("heading", name="Meet Slipstream").count()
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
    for name in ("", "today", "activity", "memory", "settings/ai", "settings/advanced"):
        page.evaluate("h => location.hash = h", name)
        page.wait_for_timeout(250)
        assert page.evaluate("document.documentElement.scrollWidth - innerWidth") <= 1, name
