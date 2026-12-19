"""Guard: only known files may call the actions that reach the outside world (run by CI with the rest)."""
import re
from pathlib import Path

APP = Path(__file__).resolve().parents[1] / "app"


def _sources():
    return {p.relative_to(APP).as_posix(): p.read_text(encoding="utf-8-sig") for p in APP.rglob("*.py")}


# the calls that act on the world, and the only files that may make them. A new caller must go through risk.py first
# and then be added here on purpose.
SINKS = {
    r"\bemail_client\.send\(": {"agents/comms_agent.py"},
    r"\.call_tool\(": {"agent.py", "mcp_hub.py"},
    r"\bphone\.command\(": {"agents/phone_agent.py", "mcp_tools.py", "tools_ext.py"},
    r"\bgroww\.(?:place|cancel)_order\(": {"tools_ext.py"},
    r"\bbrowser_use import .*\bAgent\b": {"browser_use_runner.py"},
    r"\bbrowser_runtime\.open_browser\(": {"agents/browser_agent.py"},
}


def test_side_effect_sinks_have_only_known_callers():
    for pattern, allowed in SINKS.items():
        callers = {name for name, text in _sources().items() if re.search(pattern, text)}
        assert callers <= allowed, (pattern, callers - allowed)
