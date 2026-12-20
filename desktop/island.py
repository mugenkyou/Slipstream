"""The island's shape: the window keeps one width, and what you see of it is a centred rounded rectangle that springs
between sizes. Plain maths, so it can be tested without a screen; the_slipstream.py applies it to the window."""
from __future__ import annotations

import math

W, PILL_H, H_MAX = 440, 46, 600      # CSS px: window width, collapsed height, tallest the island may grow
COMPACT_W, RADIUS = 200, 23          # overlay.html uses the same numbers


def _clamp(v: float, low: float, high: float) -> float:
    return max(low, min(v, high))


def size(width: float, height: float) -> tuple[int, int]:
    """What the page asked for, kept inside the window."""
    return int(_clamp(round(width), PILL_H, W)), int(_clamp(round(height), PILL_H, H_MAX))


def spring(t: float) -> float:
    """0 to 1 with a very small overshoot (under 2%)."""
    return 1.0 if t >= 1 else 1 - math.exp(-8 * max(t, 0)) * math.cos(5 * max(t, 0))


def frames(start: tuple[int, int], end: tuple[int, int], count: int = 18) -> list[tuple[int, int]]:
    out = [size(*(a + (b - a) * spring(i / count) for a, b in zip(start, end))) for i in range(1, count)]
    return [*out, end]


def region(width: int, height: int, scale: float) -> tuple[int, int, int, int, int]:
    """Left, top, right, bottom and corner diameter in real pixels, for CreateRoundRectRgn."""
    left = round((W - width) / 2 * scale)
    return left, 0, left + round(width * scale) + 1, round(height * scale) + 1, round(min(2 * RADIUS, height) * scale)


def keep_inside(x: int, y: int, width: int, height: int, work: tuple[int, int, int, int]) -> tuple[int, int]:
    """Move a window back inside one monitor's work area (left, top, right, bottom). Monitors can sit at negative positions."""
    left, top, right, bottom = work
    return int(_clamp(x, left, max(left, right - width))), int(_clamp(y, top, max(top, bottom - height)))
