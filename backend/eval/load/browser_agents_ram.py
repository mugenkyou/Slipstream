"""Measure what N browser agents cost in RAM: one Chromium launched exactly as Slipstream's browser agents do
(app/browser_runtime.py), one tab per agent, every tab loading a real page at the same time.
  python eval/load/browser_agents_ram.py [max_agents] [--headed]
Prints JSON lines: agents, Chromium RAM (MB, whole process tree), PC RAM used %, free MB, seconds to load all tabs."""
import asyncio
import ctypes
import json
import subprocess
import sys
import time
from ctypes import wintypes

from playwright.async_api import async_playwright

SITES = ["https://en.wikipedia.org/wiki/Hyderabad", "https://github.com/trending", "https://news.ycombinator.com/",
         "https://www.youtube.com/", "https://www.amazon.in/", "https://www.bbc.com/news", "https://www.reddit.com/r/india/",
         "https://stackoverflow.com/questions"]


class MS(ctypes.Structure):
    _fields_ = [("dwLength", wintypes.DWORD), ("dwMemoryLoad", wintypes.DWORD)] + \
               [(n, ctypes.c_ulonglong) for n in ("ullTotalPhys", "ullAvailPhys", "a", "b", "c", "d", "e")]


def pc_ram() -> tuple[int, int]:
    ms = MS(); ms.dwLength = ctypes.sizeof(MS)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(ms))
    return ms.dwMemoryLoad, round(ms.ullAvailPhys / 2**20)


def chromium_mb() -> int:
    """Private memory of every process of Playwright's own Chromium (not the user's Brave or Chrome)."""
    ps = ("(Get-Process | Where-Object { $_.Path -like '*ms-playwright*' } | "
          "Measure-Object -Property PrivateMemorySize64 -Sum).Sum")
    out = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True).stdout.strip()
    return round(int(out or 0) / 2**20)


async def main(max_agents: int, headed: bool) -> None:
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=not headed,
                                           args=["--start-maximized", "--disable-blink-features=AutomationControlled"])
        ctx = await browser.new_context(viewport={"width": 1280, "height": 800}, locale="en-IN", timezone_id="Asia/Kolkata")
        used, free = pc_ram()
        print(json.dumps({"agents": 0, "chromium_mb": chromium_mb(), "pc_used_pct": used, "pc_free_mb": free}), flush=True)
        pages = []
        for n in range(1, max_agents + 1):
            page = await ctx.new_page()
            pages.append(page)
            t = time.monotonic()
            await asyncio.gather(*(p.goto(SITES[i % len(SITES)], wait_until="load", timeout=45000) for i, p in enumerate(pages)),
                                 return_exceptions=True)
            secs = round(time.monotonic() - t, 1)
            await asyncio.sleep(2)
            used, free = pc_ram()
            print(json.dumps({"agents": n, "chromium_mb": chromium_mb(), "pc_used_pct": used,
                              "pc_free_mb": free, "load_all_s": secs}), flush=True)
        await browser.close()


if __name__ == "__main__":
    asyncio.run(main(int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].isdigit() else 8, "--headed" in sys.argv))
