"""The desktop launcher restarts a crashed backend a limited number of times."""
import importlib.machinery
import importlib.util
from pathlib import Path

PATH = Path(__file__).resolve().parents[2] / "desktop" / "launch_slipstream.pyw"


def load():
    loader = importlib.machinery.SourceFileLoader("launcher", str(PATH))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader("launcher", loader))
    loader.exec_module(module)
    return module


class Exits:
    def __init__(self, code):
        self.code = code

    def wait(self):
        return self.code


def run(monkeypatch, first_code):
    launcher, starts, pauses = load(), [], []
    monkeypatch.setattr(launcher, "healthy", lambda: False)
    monkeypatch.setattr(launcher.time, "sleep", pauses.append)
    monkeypatch.setattr(launcher, "start_backend", lambda: starts.append(1) or Exits(1))
    launcher.watch(Exits(first_code))
    return len(starts), pauses


def test_a_backend_that_keeps_crashing_is_retried_three_times(monkeypatch):
    assert run(monkeypatch, 1) == (3, [2, 10, 60])


def test_a_clean_exit_is_not_restarted(monkeypatch):
    assert run(monkeypatch, 0) == (0, [])
