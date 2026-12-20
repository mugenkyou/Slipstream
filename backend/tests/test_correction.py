from app import db, router, sessions
from app.events import current_task
from app.pc import control


def _running(text, session):
    return router.open_turn(text, "desktop", session_id=session, language=None)


def test_a_correction_stops_the_running_request_and_keeps_its_words():
    session = sessions.current_id()
    _running("open Notepad and write a project description", session)
    began = control.epoch()
    out = router.correct("Actually, use VS Code instead", session)
    assert control.epoch() > began and control.last_reason == "you changed the request"
    assert out.startswith("Actually, use VS Code instead") and "open Notepad and write a project description" in out


def test_an_ordinary_message_stops_nothing():
    session = sessions.current_id()
    _running("open Notepad", session)
    began = control.epoch()
    assert router.correct("what is on my calendar", session) == "what is on my calendar"
    assert control.epoch() == began


def test_a_correction_with_nothing_running_is_left_alone():
    began = control.epoch()
    assert router.correct("actually, never mind", "no-such-session") == "actually, never mind"
    assert control.epoch() == began


def test_answering_a_question_or_saying_no_thanks_stops_nothing():
    session = sessions.current_id()
    asked = _running("remind me to call Raj", session)
    db.insert("approvals", {"id": db.new_id("appr"), "task_id": asked, "agent_id": None, "kind": "clarification", "action_type": "ask",
                            "risk": "low", "title": "What time?", "target": "", "payload": {}, "options": [], "status": "pending",
                            "created_at": db.now()})
    began = control.epoch()
    assert router.correct("actually, 6 pm", session) == "actually, 6 pm"
    for said in ("No, thanks", "wait 5 minutes then open YouTube"):
        assert not router._CORRECTION.search(said), said
    assert control.epoch() == began
    db.execute("UPDATE approvals SET status = 'expired' WHERE task_id = ?", [asked])
