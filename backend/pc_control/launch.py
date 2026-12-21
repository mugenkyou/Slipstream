"""Keep the existing overlay styling. Windows-MCP owns pointer motion and takeover.

A second, unguarded SetCursorPos loop here could override user motion before
the server's own click handler had a chance to detect it.
"""
import sys

from windows_mcp.desktop import control_overlay, control_overlay_art

control_overlay_art._notice_bitmap = lambda *a, **k: None
control_overlay._notice_bitmap = lambda *a, **k: None

from windows_mcp.__main__ import main  # noqa: E402

if __name__ == "__main__":
    sys.argv = ["windows-mcp", *sys.argv[1:]]
    main()
