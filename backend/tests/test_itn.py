import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.indic_itn import parse  # noqa: E402

T = date(2026, 11, 21)  # a Saturday


def got(text):
    return [(e.kind, e.display, e.ambiguous) for e in parse(text, T)]


def test_money_in_code_mix():
    assert got("Raj uncle ki padi hazaar ellundi pampu") == [("amount", "₹10,000", False), ("date", "Mon 23 Nov", False)]
    assert got("rendu vela aidu vandalu rupayalu kattali") == [("amount", "₹2,500", False)]
    assert got("dedh lakh transfer karo") == [("amount", "₹1,50,000", False)]
    assert got("saadhe teen hazaar ka bill") == [("amount", "₹3,500", False)]
    assert got("రెండు వేల రూపాయలు రాజ్ కి పంపు") == [("amount", "₹2,000", False)]
    assert got("ఐదు వందలు పంపు") == [("amount", "₹500", False)]


def test_dates_and_times():
    assert got("pay 15k rent on the 1st") == [("amount", "₹15,000", False), ("date", "Tue 01 Dec", False)]
    assert got("vachhe guruvaram saayantram 6 ki meeting") == [("date", "Thu 26 Nov", False), ("time", "18:00", False)]
    assert got("25 nov ki dentist appointment") == [("date", "Wed 25 Nov", False)]
    assert got("meeting at 6 pm") == [("time", "18:00", False)]


def test_kal_uses_tense_and_never_guesses_blind():
    assert got("kal paanch sau bhejna hai")[0] == ("date", "Sun 22 Nov", False)
    assert got("kal maine paanch sau bheje the")[0] == ("date", "Fri 20 Nov", False)
    assert got("kal")[0][2] is True  # no tense cue -> ambiguous, ask


def test_ordinary_words_are_not_numbers():
    assert got("what do you think") == []
    assert got("send it to one person") == []
