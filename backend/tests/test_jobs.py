"""The job runner and the score (test cases 4.3, 4.27, 10.7). No real services are called."""
from datetime import datetime, timezone

import pytest

from app.services import jobs, supabase, telegram
from tests.fakedb import FakeDB

LONG_AGO = "2026-01-01T00:00:00+00:00"
FACTS = {"main_audience": "working_professionals", "ages": ["15_24", "25_44", "45_plus"], "parking": "limited",
         "reach_estimate": 9000, "rides_estimate": 900, "visibility": ["booth", "stage", "logo", "pickup_point"]}
RULES = {"version": 2, "audience_fit": 30, "mobility_demand": 25, "measurable_value": 20, "brand_visibility": 25,
         "min_weeks": 4, "cities": ["Phnom Penh"], "event_types": ["Sports"]}


def job(n, kind, data, **more):
    return {"id": n, "kind": kind, "unique_key": f"{kind}:{n}", "input": data, "state": "waiting", "tries": 0,
            "run_after": LONG_AGO, "started_at": None, "error": None, **more}


@pytest.fixture
def db(monkeypatch):
    fake = FakeDB(
        processing_jobs=[job(1, "score_request", {"request_id": "r1"})],
        requests=[{"id": "r1", "file_id": "f1", "score": None, "submitted_at": "2026-12-25T03:00:00+00:00",
                   "event_date": "2027-04-10", "city": "Phnom Penh", "event_type": "Sports", "people": 300}],
        proposal_files=[{"id": "f1", "ai_result": {"is_proposal": True, "score_facts": FACTS}}],
        rules_versions=[{**RULES, "version": 1, "cities": []}, RULES],
    )
    monkeypatch.setattr(supabase, "db", lambda: fake)
    return fake


def test_score_is_saved_and_next_jobs_are_added(db):
    assert jobs.run() == 1
    request = db.tables["requests"][0]
    assert (request["score"], request["rules_version"]) == (75, 2)
    assert sum(request["score_parts"].values()) == 75
    # 300 people is fine: a small event gets no warning (D-61)
    assert [(c["rule"], c["ok"]) for c in request["rule_checks"]] == [("notice", True), ("city", True), ("event_type", True)]
    assert [j["kind"] for j in db.tables["processing_jobs"][1:]] == ["advice", "group_alert"]


def test_running_again_adds_nothing(db):
    jobs.run()
    jobs.score_request({"request_id": "r1"})
    assert len(db.tables["processing_jobs"]) == 3


def test_a_job_is_taken_only_once(db):
    waiting = supabase.due_jobs(["score_request"], 10)
    assert supabase.claim_job(waiting[0]) is True
    assert supabase.claim_job(waiting[0]) is False


def test_three_tries_then_failed(db):
    db.tables["proposal_files"][0]["ai_result"] = None
    row = db.tables["processing_jobs"][0]
    for tries, state in ((1, "waiting"), (2, "waiting"), (3, "failed")):
        row["run_after"] = LONG_AGO
        assert jobs.run() == 0
        assert (row["tries"], row["state"]) == (tries, state)


def test_stuck_job_is_tried_again(db):
    row = db.tables["processing_jobs"][0]
    row.update(state="running", tries=1, started_at=LONG_AGO)
    jobs.run()
    assert row["state"] == "waiting" and row["error"] == "stopped in the middle"


def test_jobs_without_a_handler_stay_waiting(db):
    db.tables["processing_jobs"] = [job(1, "advice", {"request_id": "r1"})]
    assert jobs.run() == 0
    assert db.tables["processing_jobs"][0]["state"] == "waiting"


def test_jobs_run_calls_tell_event_and_group_alert(db, monkeypatch):
    called = []
    monkeypatch.setattr(jobs.tell_event, "tell_event", lambda event_id: called.append(("tell_event", event_id)))
    monkeypatch.setattr(jobs.group_alert, "group_alert", lambda request_id: called.append(("group_alert", request_id)))
    db.tables["processing_jobs"] = [
        job(1, "tell_event", {"event_id": 42}),
        job(2, "group_alert", {"request_id": "r1"}),
    ]
    assert jobs.run() == 2
    assert called == [("tell_event", 42), ("group_alert", "r1")]
    assert [j["state"] for j in db.tables["processing_jobs"]] == ["done", "done"]


def test_waiting_message_is_sent_once(db, monkeypatch):
    sent, delivered = [], []
    monkeypatch.setattr(telegram, "send_message", lambda chat, text: sent.append((chat, text)) or 99)
    monkeypatch.setattr(supabase, "offer_delivered", delivered.append)
    db.tables["organizers"] = [{"id": "o1", "tg_chat_id": 5}]
    db.tables["messages"] = [{"id": 7, "organizer_id": "o1", "offer_id": "of1", "sender": "staff", "body": "Hello", "delivery": "waiting"}]
    db.tables["processing_jobs"] = [job(1, "send_message", {"message_id": 7})]
    jobs.run()
    jobs.send_message({"message_id": 7})
    assert sent == [(5, "Hello")] and set(delivered) == {"of1"}
    assert db.tables["messages"][0]["delivery"] == "sent"


def message_db(db, **more):
    db.tables["organizers"] = [{"id": "o1", "tg_chat_id": 5}]
    db.tables["messages"] = [{"id": 7, "organizer_id": "o1", "offer_id": None, "sender": "bot", "body": "Hello",
                              "delivery": "waiting", "created_at": LONG_AGO, **more}]
    db.tables["processing_jobs"] = [job(1, "send_message", {"message_id": 7})]
    return db.tables["processing_jobs"][0]


def test_a_new_bot_reply_is_left_to_the_bot(db, monkeypatch):
    sent = []
    monkeypatch.setattr(telegram, "send_message", lambda chat, text: sent.append(text) or 99)
    row = message_db(db, created_at=datetime.now(timezone.utc).isoformat())
    jobs.run()
    assert sent == [] and (row["state"], row["tries"]) == ("waiting", 0)
    assert row["run_after"] > datetime.now(timezone.utc).isoformat()


def test_an_old_unsent_bot_reply_is_sent(db, monkeypatch):
    sent = []
    monkeypatch.setattr(telegram, "send_message", lambda chat, text: sent.append(text) or 99)
    message_db(db)
    assert jobs.run() == 1 and sent == ["Hello"]


def test_bot_offer_retry_keeps_three_buttons(db, monkeypatch):
    sent, delivered = [], []
    monkeypatch.setattr(telegram, "send_buttons", lambda chat, text, markup: sent.append((chat, text, markup)) or 77)
    monkeypatch.setattr(supabase, "offer_delivered", delivered.append)
    message_db(db, sender="bot", offer_id="of-123", body="Good news!")
    assert jobs.run() == 1
    assert len(sent) == 1
    assert sent[0][0] == 5 and sent[0][1] == "Good news!"
    labels = [b["text"] for row in sent[0][2] for b in row]
    assert labels == ["✅ Accept", "💬 Counter", "❌ Decline"]
    assert delivered == ["of-123"]


def test_offer_date_is_saved_on_the_second_try(db, monkeypatch):
    sent, saved = [], []

    def offer_delivered(offer_id):
        saved.append(offer_id)
        if len(saved) == 1:
            raise RuntimeError("database down")

    monkeypatch.setattr(telegram, "send_message", lambda chat, text: sent.append(text) or 99)
    monkeypatch.setattr(supabase, "offer_delivered", offer_delivered)
    row = message_db(db, sender="staff", offer_id="of1")
    jobs.run()
    row["run_after"] = LONG_AGO
    jobs.run()
    assert sent == ["Hello"] and saved == ["of1", "of1"] and row["state"] == "done"


def test_a_sent_message_is_never_marked_failed(db, monkeypatch):
    def down(_):
        raise RuntimeError("database down")

    monkeypatch.setattr(supabase, "offer_delivered", down)
    row = message_db(db, sender="staff", offer_id="of1", delivery="sent")
    for _ in range(3):
        row["run_after"] = LONG_AGO
        jobs.run()
    assert row["state"] == "failed" and db.tables["messages"][0]["delivery"] == "sent"


def test_timer_endpoint_runs_the_jobs(db, monkeypatch):
    from fastapi.testclient import TestClient

    from app.services import reminders
    monkeypatch.setattr(reminders, "run", lambda: None)
    monkeypatch.setattr(supabase, "close_due", lambda: 0)

    from app.main import app
    r = TestClient(app).post("/api/v1/internal/run-jobs", headers={"X-Cron-Secret": "test-cron-secret-1"})
    assert r.json() == {"ok": True, "jobs": 1}
