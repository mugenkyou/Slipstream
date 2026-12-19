"""Draw the Slipstream logo: one swirly ink line (a stroke with a single loop) on a white rounded square.
The earlier mark; the app's icon now comes from the brand kit. Writes desktop/assets/old-logo/slipstream.png (1024 px) and .ico (16-256 px).
  python desktop/make_logo.py"""
import math
import pathlib

from PIL import Image, ImageDraw

OUT = pathlib.Path(__file__).resolve().parent / "assets" / "old-logo"      # never over the brand icon
OUT.mkdir(exist_ok=True)
S = 4096                      # drawn 4x larger, then scaled down for smooth edges
INK, WHITE = (26, 23, 20, 255), (255, 255, 255, 255)


def path(n=2400, scale=0.76):
    """One horizontal pen line with a single loop in the middle (a prolate cycloid over one period, flat tails)."""
    a, b = 1.0, 2.3
    pts = []
    tail = 2.2                                       # straight lead-in and lead-out, in curve units
    x0, y0 = a * -math.pi - b * math.sin(-math.pi), -(a - b * math.cos(-math.pi))
    for i in range(300):
        pts.append((x0 - tail + tail * i / 300, y0))
    for i in range(n):
        t = -math.pi + 2 * math.pi * i / (n - 1)
        pts.append((a * t - b * math.sin(t), -(a - b * math.cos(t))))
    x1 = pts[-1][0]
    for i in range(1, 301):
        pts.append((x1 + tail * i / 300, y0))
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    k = scale * S / (max(xs) - min(xs))
    cx, cy = (max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2
    return [(S / 2 + (x - cx) * k, S / 2 + (y - cy) * k) for x, y in pts]


def mark(size: int, ink=INK, bg=WHITE, rounded: bool = True, scale: float = 0.76, weight: float = 0.032) -> Image.Image:
    """The logo at `size` px: the ink line on a rounded white square (bg=None: transparent, no square)."""
    s = size * 4
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    if bg is not None:
        if rounded:
            d.rounded_rectangle([0, 0, s - 1, s - 1], radius=int(s * 0.22), fill=bg)
        else:
            d.rectangle([0, 0, s - 1, s - 1], fill=bg)
    pts = [(x * s / S, y * s / S) for x, y in path(scale=scale)]
    r = s * weight
    for i, (x, y) in enumerate(pts):          # a stroke that tapers a little at both ends, like a pen line
        f = min(1.0, i / 120, (len(pts) - 1 - i) / 120) ** 0.5
        rr = r * (0.45 + 0.55 * f)
        d.ellipse([x - rr, y - rr, x + rr, y + rr], fill=ink)
    return img.resize((size, size), Image.LANCZOS)


if __name__ == "__main__":
    big = mark(1024)
    big.save(OUT / "slipstream.png")
    big.save(OUT / "slipstream.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    print("wrote", OUT / "slipstream.png", OUT / "slipstream.ico")
