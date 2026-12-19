import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("DATA_DIR", tempfile.mkdtemp(prefix="slipstream_names_"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import db, names, seed  # noqa: E402

db.conn()
seed.seed()
IDX = names.NameIndex.from_memory()


def ids(text):
    corrected, hits = names.find_names(text, IDX)
    return corrected, {(tuple(h.entity_ids), h.ambiguous) for h in hits}


def test_split_name_is_rejoined():
    corrected, hits = ids("send the deck to and kit by tonight")
    assert corrected == "send the deck to Ankit by tonight"
    assert (("ent_ankit",), False) in hits


def test_two_rajs_are_flagged_not_guessed():
    _, hits = ids("Send Raj the payments API notes")
    assert (("ent_raj_kumar", "ent_raj_malhotra"), True) in hits


def test_alias_disambiguates():
    assert (("ent_raj_malhotra",), False) in ids("pay rent to raj uncle")[1]
    assert (("ent_raj_kumar",), False) in ids("RK ki deck pampu")[1]


def test_native_scripts_and_case_markers():
    assert (("ent_raj_kumar", "ent_raj_malhotra"), True) in ids("రాజ్‌కి deck పంపు")[1]
    assert (("ent_amma",), False) in ids("అమ్మకి call చేయి")[1]
    assert (("ent_priya",), False) in ids("प्रिया को मेल भेजो")[1]


def test_spelling_variant_corrected_and_unknown_left_alone():
    assert ids("Ankith ko report bhejo")[0] == "Ankit ko report bhejo"
    assert ids("Rajesh ki mail chey")[1] == set()
    assert ids("what bills are due this week")[1] == set()
