"""Visit every page at five sizes on a throwaway backend (no AI key); print overflow, console errors and unnamed controls.

    backend/.venv/Scripts/python docs/audits/artifacts/ui_crawl.py
"""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "benchmarks"))
import bench  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

PAGES = ["", "today", "activity", "insights", "memory", "profile", "trace", "evals"] + [
    f"settings/{s}" for s in ("appearance", "ai", "voice", "devices", "privacy", "advanced", "about")]
SIZES = [(390, 844), (768, 1024), (1280, 800), (1366, 768), (1920, 1080)]
PROBE = """() => ({over: document.documentElement.scrollWidth - innerWidth,
  unnamed: [...document.querySelectorAll('button,a[href],input,select,textarea')].filter(e => e.offsetParent &&
    !(e.innerText || e.getAttribute('aria-label') || e.title || e.placeholder || e.labels?.length)).map(e => e.outerHTML.slice(0, 90)),
  small: [...document.querySelectorAll('button,a[href],select')].filter(e => e.offsetParent && e.getBoundingClientRect().height < 24).length,
  dialogs: document.querySelectorAll("dialog[open]").length,
  text: document.querySelector("main")?.innerText.trim().length ?? -1})"""

with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
    server = bench.Server(folder, model=False)
    server.start()
    try:
        base = f"http://127.0.0.1:{server.port}"
        assert server.call("PUT", "/api/v1/ui", {"onboarded": True})[0] == 200
        with sync_playwright() as p:
            browser = p.chromium.launch()
            for width, height in SIZES:
                page = browser.new_page(viewport={"width": width, "height": height})
                errors: list[str] = []
                page.on("console", lambda m: m.type == "error" and errors.append(m.text))
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.goto(f"{base}/app2/?token={bench.TOKEN}")
                page.wait_for_timeout(800)
                bad, unnamed, small = [], set(), 0
                for name in PAGES:
                    page.evaluate("h => location.hash = h", name)
                    page.wait_for_timeout(350)
                    r = page.evaluate(PROBE)
                    if r["over"] > 1 or r["text"] <= 0 or r["dialogs"]:
                        bad.append(f"{name or 'talk'} overflow={r['over']} text={r['text']} dialogs={r['dialogs']}")
                    unnamed.update(r["unnamed"])
                    small = max(small, r["small"])
                print(f"{width}x{height}: {len(PAGES)} pages; problems {bad or 'none'}; unnamed controls {len(unnamed)} "
                      f"{sorted(unnamed)[:4]}; console errors {len(errors)} {errors[:3]}; most controls under 24px on a page: {small}")
                page.close()
            browser.close()
    finally:
        server.proc.terminate()
