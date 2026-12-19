"""Two-speed memory: nothing embeds during a live call; after it, the conversation is indexed, consolidated into
facts/commitments/summary, and pending work is started."""

import asyncio
import os
import sys
import tempfile
from pathlib import Path

os.environ["DATA_DIR"] = tempfile.mkdtemp(prefix="slipstream_cons_")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import consolidate, db, embeddings, knowledge, memory, sessions  # noqa: E402
from app import llm as llm_pkg  # noqa: E402
from app.knowledge import Extraction, XCommitment, XFact  # noqa: E402


class FakeLLM:
    name = "fake"

    def configured(self):
        return True

    async def text(self, prompt, tier):
        return "User asked to renew the passport by Friday and mentioned Raj uncle's rent of 5000 rupees."

    async def json(self, prompt, model, tier):
        assert "Whole conversation" in prompt.user          # one pass over the full call, not per sentence
        return Extraction(facts=[XFact(text="Raj uncle's rent is 5000 rupees", subject="Raj uncle", predicate="rent",
                                       object="5000", object_is_entity=False)],
                          commitments=[XCommitment(title="Renew passport", kind="task", importance=5, effort=3)])


def test_live_call_pauses_embeddings_and_turns_stay_cheap():
    db.conn()
    embeddings.set_live(True)
    assert embeddings.live() and not embeddings.ready()
    assert embeddings.embed(["hello"]) is None
    row = sessions.add_turn("user", "I need to renew my passport by Friday", "phone")
    assert row["text"]
    # no per-turn extraction/embedding was scheduled: no vectors, no commitments yet
    consolidate.init()
    assert db.query("SELECT count(*) n FROM turn_vectors")[0]["n"] == 0
    assert knowledge.open_commitments() == []
    embeddings.set_live(False)
    assert not embeddings.live()


def test_after_call_consolidation():
    async def go():
        llm_pkg.llm.providers = [FakeLLM()]
        sid = sessions.current_id()
        sessions.add_turn("user", "Raj uncle's rent is 5000 rupees, remind me", "phone")
        sessions.add_turn("assistant", "Noted.", "phone")
        out = await consolidate.consolidate(sid, force=True)
        assert out["indexed_turns"] >= 2 and out["commitments"] == 1 and out["facts"] == 1
        assert "passport" in out["summary"]
        cm = db.query("SELECT * FROM commitments WHERE title = 'Renew passport'")
        assert cm and cm[0]["status"] == "running"                  # started after the call, in priority order
        assert "Renew passport" in out["started"]
        s = db.get("sessions", "id", sid)
        assert s["consolidated_at"] and "passport" in s["summary"]
        meta = db.query("SELECT t.meta FROM turn_vectors t JOIN session_turns s ON s.seq = t.seq WHERE s.text LIKE 'Raj uncle%' AND t.session_id = ? LIMIT 1", [sid])[0]["meta"]
        assert {"daypart", "script", "weekday", "intent", "words", "at"} <= set(meta) and meta["device"] == "phone"
        assert any("rent" in m["content"].lower() for m in memory.search("rent", 5))
        again = await consolidate.consolidate(sid)                                   # idempotent
        assert again.get("skipped")
        # a session that never ends keeps becoming memory: only the NEW turns are processed next time
        import time as _t
        _t.sleep(0.01)
        sessions.add_turn("user", "My dentist appointment is on Tuesday at 4 pm", "phone")
        more = await consolidate.consolidate(sid)
        assert not more.get("skipped") and more["indexed_turns"] >= 1
        assert (await consolidate.consolidate(sid)).get("skipped")
    asyncio.run(go())
