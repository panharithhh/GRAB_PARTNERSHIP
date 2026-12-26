"""/me, the request list and one request (test cases 4.2, 9.1 to 9.3). No real services are called."""
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services import supabase
from tests.fakedb import FakeDB

AUTH = {"Authorization": "Bearer good"}
ONE = "00000000-0000-0000-0000-00000000000a"
TWO = "00000000-0000-0000-0000-00000000000b"


def request_row(rid, code, name, score, status="submitted"):
    return {"id": rid, "code": code, "name": name, "organizer_id": "o1", "file_id": "f1", "status": status,
            "status_at": "2026-12-24T00:00:00+00:00", "submitted_at": "2026-12-24T00:00:00+00:00", "event_type": "Sports",
            "city": "Phnom Penh", "venue": "Hall", "event_date": "2027-04-10", "people": 5000, "support_amount": 5000.0,
            "support_note": "", "score": score, "score_parts": None, "rules_version": None, "rule_checks": None, "advice": None,
            "contact_name": "Nary", "org_name": "Coast", "phone": "012", "agreed_amount": None, "agreed_includes": None,
            "approved_at": None}


@pytest.fixture
def client(monkeypatch):
    fake = FakeDB(
        requests=[request_row(ONE, "R1001", "Low Fair", 40), request_row(TWO, "R1002", "Coast Music", 82)],
        organizers=[{"id": "o1", "contact_name": "Nary", "org_name": "Coast", "phone": "012", "tg_chat_id": 777}],
        rules_versions=[{"version": 1, "low_score_below": 60}],
        proposal_files=[{"id": "f1", "r2_key": "secret/key.pdf", "file_name": "a.pdf", "ai_result": None}],
    )
    monkeypatch.setattr(supabase, "db", lambda: fake)
    monkeypatch.setattr(supabase, "user_id_from_token", lambda t: "s1" if t == "good" else None)
    monkeypatch.setattr(supabase, "get_staff", lambda _: {"user_id": "s1", "display_name": "Dara", "role": "admin", "disabled_at": None})
    monkeypatch.setattr(supabase, "budget_left", lambda: 17400.0)
    return TestClient(app)


def test_me(client):
    assert client.get("/api/v1/me", headers=AUTH).json() == {"name": "Dara", "role": "admin"}


@pytest.mark.parametrize("path", ["/me", "/requests", f"/requests/{ONE}"])
def test_sign_in_is_needed(client, path):
    assert client.get("/api/v1" + path).status_code == 401


def test_list_puts_low_scores_last(client):
    body = client.get("/api/v1/requests", headers=AUTH).json()
    assert [i["code"] for i in body["items"]] == ["R1002", "R1001"]
    assert body["counts"]["submitted"] == 2 and body["counts"]["approved"] == 0
    assert set(body["items"][0]) == {"id", "code", "name", "organizer", "date", "people", "asked", "hasPackages",
                                     "status", "score", "note", "missesRule"}


def test_search_and_status(client):
    assert len(client.get("/api/v1/requests?q=coast%20music", headers=AUTH).json()["items"]) == 1
    assert client.get("/api/v1/requests?status=approved", headers=AUTH).json()["items"] == []


def test_detail_has_the_agreed_names_and_no_secrets(client):
    r = client.get(f"/api/v1/requests/{TWO}", headers=AUTH)
    assert set(r.json()) == {"id", "code", "status", "name", "type", "city", "venue", "date", "people", "asked", "note",
                             "packages", "rival_app", "score", "score_parts", "score_notes", "weights", "rule_checks",
                             "advice", "offer", "organizer_said", "organizer", "agreed", "budget_left", "history"}
    assert "secret/key" not in r.text and "777" not in r.text


def test_unknown_request(client):
    assert client.get("/api/v1/requests/00000000-0000-0000-0000-0000000000ff", headers=AUTH).status_code == 404
