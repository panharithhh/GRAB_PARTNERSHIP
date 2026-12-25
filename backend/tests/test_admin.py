"""Admin endpoints (test cases 8.x and 10.3). No real services are called."""
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services import supabase

ME = "00000000-0000-0000-0000-000000000001"
OTHER = "00000000-0000-0000-0000-000000000002"
AUTH = {"Authorization": "Bearer good"}
SCORING = {"audience_fit": 30, "mobility_demand": 25, "measurable_value": 20, "brand_visibility": 25,
           "min_weeks": 4, "min_people": 500, "reach_percent": 50, "cities": ["Phnom Penh"], "event_types": ["Sports"]}
SETTINGS = {"monthly_budget": 25000, "max_proposals_per_day": 3, "max_wrong_files_per_day": 3,
            "offer_days": 7, "quiet_hours": 24, "contact_days": 3, "group_alerts": True}
ANSWER = {"question": "Do you give free rides?", "answer": "We can talk about promo codes."}

CALLS = [("PUT", "/scoring", SCORING), ("PUT", "/settings", SETTINGS), ("GET", "/bot-answers", None),
         ("POST", "/bot-answers", ANSWER), ("PUT", "/bot-answers/1", ANSWER), ("DELETE", "/bot-answers/1", None),
         ("GET", "/bot-questions", None), ("GET", "/staff", None), ("PATCH", f"/staff/{OTHER}", {"role": "admin"})]


@pytest.fixture
def client(monkeypatch):
    staff = {"user_id": ME, "display_name": "Dara", "role": "admin", "disabled_at": None}
    saved = []
    monkeypatch.setattr(supabase, "user_id_from_token", lambda t: ME if t == "good" else None)
    monkeypatch.setattr(supabase, "get_staff", lambda _: staff)
    for name, result in {"add_rules_version": 3, "update_settings": None, "bot_answers": [], "add_bot_answer": 13,
                         "update_bot_answer": True, "remove_bot_answer": True, "open_bot_questions": [],
                         "staff_list": [], "update_staff": True}.items():
        monkeypatch.setattr(supabase, name, lambda *a, n=name, r=result: saved.append((n, a)) or r)
    c = TestClient(app)
    c.staff, c.saved = staff, saved
    return c


def call(client, method, path, body, headers=AUTH):
    return client.request(method, "/api/v1/admin" + path, json=body, headers=headers)


def test_every_admin_route_is_checked_here():
    real = {(m.upper(), p) for p, ops in app.openapi()["paths"].items() if p.startswith("/api/v1/admin") for m in ops}
    assert len(real) == len(CALLS)


@pytest.mark.parametrize("method,path,body", CALLS)
def test_reviewer_is_refused_and_admin_gets_in(client, method, path, body):
    assert call(client, method, path, body, headers={}).status_code == 401
    client.staff["role"] = "reviewer"
    assert call(client, method, path, body).status_code == 403
    assert client.saved == []
    client.staff["role"] = "admin"
    assert call(client, method, path, body).status_code == 200


@pytest.mark.parametrize("change", [{"audience_fit": 31}, {"reach_percent": 0}, {"cities": []}, {"created_by": OTHER}])
def test_bad_scoring_is_refused(client, change):
    assert call(client, "PUT", "/scoring", {**SCORING, **change}).status_code == 422
    assert client.saved == []


def test_who_changed_it_comes_from_the_sign_in(client):
    call(client, "PUT", "/settings", SETTINGS)
    assert client.saved == [("update_settings", (SETTINGS, ME))]


@pytest.mark.parametrize("body", [{"role": "reviewer"}, {"disabled": True}])
def test_admin_cannot_lock_themselves_out(client, body):
    assert call(client, "PATCH", f"/staff/{ME}", body).status_code == 409
    assert client.saved == []


def test_same_question_twice(client, monkeypatch):
    def taken(*_):
        raise supabase.RuleError("already_exists")

    monkeypatch.setattr(supabase, "add_bot_answer", taken)
    r = call(client, "POST", "/bot-answers", ANSWER)
    assert (r.status_code, r.json()["detail"]) == (409, "already_exists")


def test_missing_answer(client, monkeypatch):
    monkeypatch.setattr(supabase, "remove_bot_answer", lambda *_: False)
    assert call(client, "DELETE", "/bot-answers/999", None).status_code == 404
