"""The model is asked once per sentence shape; after that the same shape resolves locally."""

import asyncio
import os
import sys
import tempfile
from pathlib import Path

os.environ["DATA_DIR"] = tempfile.mkdtemp(prefix="slipstream_short_")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import db, intent  # noqa: E402
from app import llm as llm_pkg  # noqa: E402

CALLS = []


class ModelLLM:
    name = "fake"

    def configured(self):
        return True

    async def json(self, prompt, model, tier):
        CALLS.append(prompt.user)
        return model(clauses=[{"text": "play despacito on youtube", "intent": "open_app", "confidence": 0.95,
                               "app": "youtube", "query": "despacito", "play": True, "device": "phone"}])


def test_second_time_skips_the_model():
    async def go():
        db.conn()
        llm_pkg.llm.providers = [ModelLLM()]
        first = await intent.understand("play despacito on youtube", "phone")
        assert first["tier"] == "rules+model" and len(CALLS) == 1
        assert first["clauses"][0]["slots"]["query"] == "despacito" and first["clauses"][0]["slots"]["play"]
        second = await intent.understand("play kesariya on youtube", "phone")
        assert len(CALLS) == 1, "same sentence shape must not call the model again"
        c = second["clauses"][0]
        assert second["tier"] == "rules+shortcut" and c["slots"]["query"] == "kesariya" and c["slots"]["play"] is True
        assert c["route"] == "tool:open_on_phone" and second["ms"] < 50
    asyncio.run(go())
