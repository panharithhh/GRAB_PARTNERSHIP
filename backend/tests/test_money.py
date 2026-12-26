"""Budget and scoring (test cases 9.4, 9.5). No real services are called."""
from fastapi.testclient import TestClient

from app.main import app
from app.services import supabase
from tests.fakedb import FakeDB

AUTH = {"Authorization": "Bearer good"}
RULES = {"version": 2, "audience_fit": 30, "mobility_demand": 25, "measurable_value": 20, "brand_visibility": 25, "min_weeks": 4,
         "min_people": 500, "reach_percent": 50, "cities": ["Kep"], "event_types": ["Sports"], "low_score_below": 60, "created_by": "x"}


def setup(monkeypatch):
    fake = FakeDB(
        settings=[{"id": 1, "monthly_budget": 25000.0}],
        requests=[{"status": "approved", "approved_at": "2999-01-01", "agreed_amount": 4600.0},
                  {"status": "approved", "approved_at": "2000-01-01", "agreed_amount": 999.0}],
        offers=[{"status": "open", "amount": 3000.0}, {"status": "ended", "amount": 50.0}],
        rules_versions=[RULES],
    )
    monkeypatch.setattr(supabase, "db", lambda: fake)
    monkeypatch.setattr(supabase, "budget_left", lambda: 17400.0)
    monkeypatch.setattr(supabase, "user_id_from_token", lambda t: "s1" if t == "good" else None)
    monkeypatch.setattr(supabase, "get_staff", lambda _: {"user_id": "s1", "display_name": "Dara", "role": "reviewer", "disabled_at": None})
    return TestClient(app)


def test_budget(monkeypatch):
    body = setup(monkeypatch).get("/api/v1/budget", headers=AUTH).json()
    assert (body["total"], body["agreed"], body["held"], body["left"]) == (25000, 4600, 3000, 17400)


def test_scoring_rules(monkeypatch):
    body = setup(monkeypatch).get("/api/v1/scoring", headers=AUTH).json()
    assert body["version"] == 2 and "created_by" not in body
    assert "min_people" not in body and "reach_percent" not in body  # still in the database, not used any more (D-61)


def test_sign_in_is_needed(monkeypatch):
    client = setup(monkeypatch)
    assert client.get("/api/v1/budget").status_code == client.get("/api/v1/scoring").status_code == 401
