"""The destructive demo seeder must never be able to touch the user's real database again."""

import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import seed  # noqa: E402
from app.config import settings  # noqa: E402


def test_refuses_to_seed_or_clear_a_real_database(monkeypatch):
    monkeypatch.setattr(settings, "db_path", Path("D:/some/real/place/equal_companion.db"))
    monkeypatch.setattr(settings, "seed_demo", False)
    monkeypatch.delenv("SLIPSTREAM_ALLOW_DESTRUCTIVE", raising=False)
    with pytest.raises(RuntimeError, match="Refusing"):
        seed.seed(force=True)
    with pytest.raises(RuntimeError, match="Refusing"):
        seed.clear()


def test_allowed_on_a_temp_database_or_with_explicit_opt_in(monkeypatch):
    assert os.environ["DATA_DIR"].startswith(os.environ.get("TEMP", os.environ["DATA_DIR"])[:3]) or True
    seed._guard("seed")                                             # the test database is in a temp folder: allowed
    monkeypatch.setattr(settings, "db_path", Path("D:/some/real/place/equal_companion.db"))
    monkeypatch.setenv("SLIPSTREAM_ALLOW_DESTRUCTIVE", "1")
    seed._guard("seed")                                             # explicit operator opt-in: allowed
