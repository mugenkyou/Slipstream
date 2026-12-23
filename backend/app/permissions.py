"""What Windows and the user really allow on this PC, for Settings > Privacy and the setup screens. Read, never assumed:
when a state cannot be read it is "unknown". Windows has no permission for reading the screen or other windows, so for those
the app's own switch is shown and that is said."""
from __future__ import annotations

import os
import sys

from .config import settings

_MIC = r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\microphone"
_TOAST = r"Software\Microsoft\Windows\CurrentVersion\PushNotifications"
PAGES = {"microphone": "ms-settings:privacy-microphone", "notifications": "ms-settings:notifications"}


def _value(root: str, key: str, name: str):
    """A registry value, or None when it is not set."""
    import winreg
    try:
        with winreg.OpenKey(getattr(winreg, root), key) as k:
            return winreg.QueryValueEx(k, name)[0]
    except OSError:
        return None


def microphone() -> str:
    if sys.platform != "win32":
        return "unknown"
    # the switch for all of Windows, the one for this user, and the one for desktop programs: one "Deny" is enough
    found = [_value("HKEY_LOCAL_MACHINE", _MIC, "Value"), _value("HKEY_CURRENT_USER", _MIC, "Value"),
             _value("HKEY_CURRENT_USER", _MIC + r"\NonPackaged", "Value")]
    return "blocked" if "Deny" in found else "allowed" if "Allow" in found else "unknown"


def notifications() -> str:
    if sys.platform != "win32":
        return "unknown"
    return "blocked" if _value("HKEY_CURRENT_USER", _TOAST, "ToastEnabled") == 0 else "allowed"       # Windows writes it only once changed


def report() -> list[dict]:
    from . import mcp_hub, perception, phone
    pc = mcp_hub.status().get(mcp_hub.PC_SERVER, {}).get("status", "off")
    lan, online = settings.host not in ("127.0.0.1", "localhost"), bool(phone.status().get("online"))
    return [
        {"id": "microphone", "name": "Microphone", "state": microphone(), "asked_by": "Windows", "can_open": sys.platform == "win32",
         "why": "To hear you. It listens only while the microphone button is on."},
        {"id": "notifications", "name": "Notifications", "state": notifications(), "asked_by": "Windows", "can_open": sys.platform == "win32",
         "why": "To tell you about reminders and when Slipstream needs you."},
        {"id": "screen", "name": "Looking at the screen", "state": "on" if settings.vision_cloud else "off", "asked_by": "Slipstream",
         "can_open": False, "now": perception.active(),
         "why": "When on, a picture of your screen goes to your AI service if a request needs it, and a blue light shows while it looks. "
                "Windows has no permission for this. It is set with VISION_CLOUD in the settings file."},
        {"id": "control", "name": "Controlling apps", "state": "on" if pc == "ready" else "starting" if pc == "starting" else "off",
         "asked_by": "Slipstream", "can_open": False,
         "why": "To read a window's buttons, click and type for you. Windows has no permission for this either; Stop all ends it at once."},
        {"id": "phone", "name": "Phone connection", "state": "on" if online else "waiting" if lan else "off", "asked_by": "Slipstream",
         "can_open": False, "why": "Lets your Android phone reach Slipstream over your Wi-Fi."},
    ]


def open_page(name: str) -> None:
    """The Windows settings page where the user can change it. Slipstream never changes it for them."""
    os.startfile(PAGES[name])                              # noqa: S606 - one of two fixed addresses
