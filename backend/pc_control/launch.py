"""Start Windows-MCP (PC control) the way Slipstream wants it on camera:
- no text panel ("AI is controlling this computer ... Ctrl + Alt + Shift + Backspace"): only the glowing edge and the AI arrow stay,
- the real mouse pointer glides to each click, so you can see where the AI is going.
The stop shortcut and "move the mouse to take over" still work; only the words are gone.
Run inside Windows-MCP's own environment: uvx --from windows-mcp@0.9.1 python pc_control/launch.py serve"""
import ctypes
import sys
import time
from ctypes import wintypes

from windows_mcp.desktop import control_overlay, control_overlay_art

control_overlay_art._notice_bitmap = lambda *a, **k: None
control_overlay._notice_bitmap = lambda *a, **k: None

from windows_mcp.desktop import service  # noqa: E402

_user32 = ctypes.windll.user32
_click = service.Desktop.click


def _glide(x: int, y: int, seconds: float = 0.25, steps: int = 14) -> None:
    p = wintypes.POINT()
    _user32.GetCursorPos(ctypes.byref(p))
    for i in range(1, steps + 1):
        t = i / steps
        t = t * t * (3 - 2 * t)                                        # ease in and out
        _user32.SetCursorPos(round(p.x + (x - p.x) * t), round(p.y + (y - p.y) * t))
        time.sleep(seconds / steps)


def click(self, loc, button: str = "left", clicks: int = 1):
    try:
        x, y = (loc[0], loc[1])
        _glide(int(x), int(y))
    except Exception:
        pass
    return _click(self, loc, button, clicks)


service.Desktop.click = click

from windows_mcp.__main__ import main  # noqa: E402

if __name__ == "__main__":
    sys.argv = ["windows-mcp", *sys.argv[1:]]
    main()
