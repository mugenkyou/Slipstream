import os
import sys
import tempfile

import pytest

# Tests must NEVER touch the user's real accounts, spend their credits, or write to their real database.
# 1) The app loads the user's .env at import, so blank every credential here, BEFORE any test imports the app.
#    (A test once sent real email through a real mailbox because it assumed email was unconfigured.)
for _name in ("EMAIL_ADDRESS", "EMAIL_APP_PASSWORD", "SMTP_HOST", "IMAP_HOST",
              "GROWW_API_KEY", "GROWW_API_SECRET", "GROWW_TOTP_TOKEN", "GROWW_TOTP_SECRET",
              "TAVILY_API_KEY", "SARVAM_API_KEY", "OPENAI_API_KEY", "COMPAT_API_KEY", "GEMINI_API_KEY", "GEMINI_KEY", "gemini_key",
              "MEM0_URL", "MEM0_TOKEN", "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_BEARER_TOKEN_BEDROCK"):
    os.environ[_name] = ""
# 2) Always a throwaway database, even when a single test file is run on its own and sets no DATA_DIR itself.
#    (A test once ran seed(force=True) against the real database and replaced the user's data with demo data.)
os.environ["DATA_DIR"] = tempfile.mkdtemp(prefix="slipstream_tests_")
os.environ.pop("DATABASE_PATH", None)
os.environ["SEED_DEMO"] = "0"
os.environ["APP_TOKEN"] = ""             # tests run against an open server, whatever .env says
os.environ.setdefault("EMBEDDINGS", "0")   # tests stay deterministic: BM25-only recall
os.environ["VOICE_LIVE_ENABLED"] = "0"
os.environ["BROWSER_HEADLESS"] = "1"       # set here: a test file setting it is too late once app.config is imported
os.environ["AGENT_MAX_CONCURRENCY"] = "5"  # the shipped default, whatever .env says (CI has no .env)


@pytest.fixture(autouse=True)
def _fresh_device_state():
    """Test files share one in-process database; device presence must not leak from one test into the next."""
    mod = sys.modules.get("app.db")
    if mod is not None:
        try:
            mod.execute("DELETE FROM devices")
            mod.execute("UPDATE approvals SET status = 'expired' WHERE status = 'pending'")   # a card left open by one file
        except Exception:
            pass
        dev = sys.modules.get("app.devices")
        if dev is not None:
            dev._last_active["device"] = ""
    yield


@pytest.fixture(autouse=True)
def _no_real_browser(monkeypatch):
    """A test that forgets to replace the browser must fail, not open a page on this PC."""
    def refuse(url):
        raise AssertionError(f"a test tried to open a real browser: {url}")
    if (mod := sys.modules.get("app.default_browser")) is not None:
        monkeypatch.setattr(mod, "_start", refuse)
    if (mod := sys.modules.get("app.windows_layout")) is not None:
        monkeypatch.setattr(mod, "show_browser", lambda *a, **k: None)


@pytest.fixture(autouse=True)
def _no_real_screen_reading(monkeypatch):
    """The check after a PC click reads the window in front; tests must never read the real one. Each read differs, so
    fake clicks count as having changed something."""
    hub = sys.modules.get("app.mcp_hub")
    if hub is not None:
        counter = iter(range(10 ** 6))

        async def controls():
            return (next(counter),)
        monkeypatch.setattr(hub, "_controls", controls)
