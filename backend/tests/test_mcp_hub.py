"""The MCP hub that connects outside servers (Windows-MCP for PC control) to the agent."""
import asyncio
import json
import threading
from types import SimpleNamespace

from app import mcp_hub, risk


def _needs_approval(real, args):
    return risk.classify_pc(real, args, risk.Screen()).decision is risk.Decision.APPROVE


def test_changes_to_the_system_need_approval():
    assert _needs_approval("PowerShell", {"command": "dir"})
    assert _needs_approval("FileSystem", {"mode": "delete", "path": "C:/x"})
    assert _needs_approval("FileSystem", {"mode": "move"})
    assert _needs_approval("Registry", {"mode": "set"})
    assert _needs_approval("Process", {"mode": "kill"})
    assert not _needs_approval("FileSystem", {"mode": "read"})
    assert not _needs_approval("Registry", {"mode": "get"})
    assert _needs_approval("Click", {"label": 3})          # an element nothing is known about is not safe
    assert not _needs_approval("App", {"mode": "launch", "name": "Camera"})


def test_start_does_nothing_under_tests():
    mcp_hub.start()
    assert mcp_hub._thread is None


class _FakeSession:
    def __init__(self):
        self.calls = []

    async def call_tool(self, name, args):
        self.calls.append((name, args))
        return SimpleNamespace(content=[SimpleNamespace(type="text", text=f"did {name}")], is_error=False)


def _with_fake_server(monkeypatch):
    loop = asyncio.new_event_loop()
    threading.Thread(target=loop.run_forever, daemon=True).start()
    session = _FakeSession()
    monkeypatch.setattr(mcp_hub, "_loop", loop)
    monkeypatch.setitem(mcp_hub._sessions, "pc", session)
    spec = {"description": "x", "schema": {"type": "object"}, "readonly": False}
    monkeypatch.setitem(mcp_hub._tools, "pc_filesystem", ("pc", "FileSystem", spec))
    monkeypatch.setitem(mcp_hub._tools, "pc_click", ("pc", "Click", spec))
    screen = risk.Screen()
    screen.read('window "Notepad"\n' + "\n".join(f'├── ({i},{i}) button "Item {i}"  [action: click]' for i in range(1, 6)))
    monkeypatch.setattr(mcp_hub, "screen", screen)
    return loop, session


def test_declined_change_never_reaches_the_pc(monkeypatch):
    loop, session = _with_fake_server(monkeypatch)

    async def no(**_):
        return {"approved": False}
    monkeypatch.setattr("app.approvals.request", no)
    out = json.loads(asyncio.run(mcp_hub.call("pc_filesystem", {"mode": "delete", "path": "C:/notes.txt"})))
    assert out["status"] == "cancelled" and session.calls == []
    loop.call_soon_threadsafe(loop.stop)


def test_plain_action_runs_on_the_hub_thread(monkeypatch):
    loop, session = _with_fake_server(monkeypatch)
    assert mcp_hub.has("pc_click") and mcp_hub.is_pc_tool("pc_click") and "pc_click" in mcp_hub.specs()
    assert asyncio.run(mcp_hub.call("pc_click", {"label": 4})) == "did Click"
    assert session.calls == [("Click", {"loc": [5, 5]})]     # the label became the spot that was judged
    loop.call_soon_threadsafe(loop.stop)
