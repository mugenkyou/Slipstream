"""Can a local model find things on a screen? `OLLAMA_VISION_MODEL=qwen3.5:4b python -m eval.vision_smoke`

Draws a picture with buttons at known places (no screenshot of this PC) and asks for each. Needs `ollama serve`."""
from __future__ import annotations

import asyncio
import os
import sys
import time

os.environ["LLM_PROVIDERS"] = "ollama"
os.environ["VISION_CLOUD"] = "0"

from PIL import Image, ImageDraw, ImageFont  # noqa: E402

from app import screen_click  # noqa: E402

BUTTONS = {"Cancel": (120, 300, 300, 370), "Send": (600, 300, 780, 370), "Settings": (600, 40, 780, 110)}


async def main() -> int:
    img = Image.new("RGB", (900, 450), "white")
    d = ImageDraw.Draw(img)
    font = ImageFont.load_default(32)
    for name, box in BUTTONS.items():
        d.rectangle(box, outline="black", width=3, fill="#dde6ff")
        d.text((box[0] + 25, box[1] + 18), name, fill="black", font=font)
    if not screen_click.can_look():
        print("FAIL no local vision model is configured")
        return 1
    hits = 0
    for name, (x0, y0, x1, y1) in BUTTONS.items():
        t = time.perf_counter()
        spot = await screen_click._ask(f"This picture is {img.width}x{img.height} pixels. Find the button labelled {name}. "
                                       'Reply {"x": <int>, "y": <int>} at its centre.', img)
        ok = bool(spot and spot.x is not None and x0 <= spot.x <= x1 and y0 <= spot.y <= y1)
        hits += ok
        print(("PASS" if ok else "FAIL"), name, (spot.x, spot.y) if spot else None, f"{time.perf_counter() - t:.1f}s")
    print(f"{hits}/{len(BUTTONS)} found")
    return 0 if hits == len(BUTTONS) else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
