"""The job runner and the score (test cases 4.3, 4.27, 10.7). No real services are called."""
import pytest

from app.services import jobs, supabase, telegram
from tests.fakedb import FakeDB

LONG_AGO = "2026-01-01T00:00:00+00:00"
FACTS = {"main_audience": "working_professionals", "ages": ["15_24", "25_44", "45_plus"], "parking": "limited",
         "reach_estimate": 9000, "rides_estimate": 900, "visibility": ["booth", "stage", "logo", "pickup_point"]}
RULES = {"version": 2, "audience_fit": 30, "mobility_demand": 25, "measurable_value": 20, "brand_visibility": 25,
         "min_weeks": 4, "min_people": 500, "reach_percent": 50, "cities": ["Phnom Penh"], "event_types": ["Sports"]}


def job(n, kind, data, **more):
    return {"id": n, "kind": kind, "unique_key": f"{kind}:{n}", "input": data, "state": "waiting", "tries": 0,
            "run_after": LONG_AGO, "started_at": None, "error": None, **more}


@pytest.fixture
def db(monkeypatch):
    fake = FakeDB(
        processing_jobs=[job(1, "score_request", {"request_id": "r1"})],
        requests=[{"id": "r1", "file_id": "f1", "score": None, "submitted_at": "2026-12-25T03:00:00+00:00",
                   "event_date": "2027-04-10", "city": "Phnom Penh", "event_type": "Sports", "people": 5000}],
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
    assert [c["ok"] for c in request["rule_checks"]] == [True] * 4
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
    db.tables["processing_jobs"] = [job(1, "tell_event", {"event_id": 1})]
    assert jobs.run() == 0
    assert db.tables["processing_jobs"][0]["state"] == "waiting"


def test_waiting_message_is_sent_once(db, monkeypatch):
    sent, delivered = [], []
    monkeypatch.setattr(telegram, "send_message", lambda chat, text: sent.append((chat, text)) or 99)
    monkeypatch.setattr(supabase, "offer_delivered", delivered.append)
    db.tables["organizers"] = [{"id": "o1", "tg_chat_id": 5}]
    db.tables["messages"] = [{"id": 7, "organizer_id": "o1", "offer_id": "of1", "body": "Hello", "delivery": "waiting"}]
    db.tables["processing_jobs"] = [job(1, "send_message", {"message_id": 7})]
    jobs.run()
    jobs.send_message({"message_id": 7})
    assert sent == [(5, "Hello")] and delivered == ["of1"]
    assert db.tables["messages"][0]["delivery"] == "sent"


def test_timer_endpoint_runs_the_jobs(db, monkeypatch):
    from fastapi.testclient import TestClient

    from app.services import reminders
    monkeypatch.setattr(reminders, "run", lambda: None)
    monkeypatch.setattr(supabase, "close_due", lambda: 0)

    from app.main import app
    r = TestClient(app).post("/api/v1/internal/run-jobs", headers={"X-Cron-Secret": "test-cron-secret-1"})
    assert r.json() == {"ok": True, "jobs": 1}
