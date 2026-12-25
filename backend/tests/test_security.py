"""The first checks from docs/SECURITY.md. No real services are called."""
import pytest
from fastapi import Depends
from fastapi.testclient import TestClient

from app.main import app
from app.security import admin_only
from app.services import jobs, reminders, supabase

ID = "00000000-0000-0000-0000-000000000001"
APPROVE = f"/api/v1/requests/{ID}/approve"
AUTH = {"Authorization": "Bearer good"}
SECRET = {"X-Telegram-Bot-Api-Secret-Token": "test-webhook-secret"}


@app.get("/test-admin")
def _admin(_=Depends(admin_only)):
    return {"ok": True}


@pytest.fixture
def client(monkeypatch):
    staff = {"user_id": ID, "display_name": "Dara", "role": "reviewer", "disabled_at": None}
    monkeypatch.setattr(supabase, "user_id_from_token", lambda t: ID if t == "good" else None)
    monkeypatch.setattr(supabase, "get_staff", lambda _: staff)
    c = TestClient(app)
    c.staff = staff
    return c


def test_health(client):
    assert client.get("/health").json() == {"ok": True}


def test_no_or_bad_sign_in(client):
    assert client.post(APPROVE, json={}).status_code == 401
    assert client.post(APPROVE, json={}, headers={"Authorization": "Bearer bad"}).status_code == 401


def test_signed_in_but_not_staff(client, monkeypatch):
    monkeypatch.setattr(supabase, "get_staff", lambda _: None)
    assert client.post(APPROVE, json={}, headers=AUTH).status_code == 403


def test_access_turned_off(client):
    client.staff["disabled_at"] = "2026-12-24"
    assert client.post(APPROVE, json={}, headers=AUTH).status_code == 403


def test_admin_pages(client):
    assert client.get("/test-admin", headers=AUTH).status_code == 403
    client.staff["role"] = "admin"
    assert client.get("/test-admin", headers=AUTH).status_code == 200


@pytest.mark.parametrize("extra", [{"amount": 1}, {"status": "approved"}, {"role": "admin"}])
def test_approve_refuses_extra_fields(client, extra):
    assert client.post(APPROVE, json=extra, headers=AUTH).status_code == 422


def test_approve_sends_only_the_package(client, monkeypatch):
    seen = []
    monkeypatch.setattr(supabase, "approve", lambda *a: seen.append(a) or 5000)
    assert client.post(APPROVE, json={"package_id": 2}, headers=AUTH).json() == {"amount": 5000}
    assert seen == [(ID, ID, 2)]


def test_approve_counter_needs_the_offer_and_no_amount(client, monkeypatch):
    seen = []
    monkeypatch.setattr(supabase, "approve_counter", lambda *a: seen.append(a) or 2000)
    url = f"/api/v1/requests/{ID}/approve-counter"
    assert client.post(url, json={"offer_id": ID}).status_code == 401
    assert client.post(url, json={}, headers=AUTH).status_code == 422
    assert client.post(url, json={"offer_id": ID, "amount": 9}, headers=AUTH).status_code == 422
    assert client.post(url, json={"offer_id": ID}, headers=AUTH).json() == {"amount": 2000}
    assert seen == [(ID, ID, ID)]


def test_ask_and_decline_need_text(client, monkeypatch):
    seen = []
    monkeypatch.setattr(supabase, "ask_info", lambda *a: seen.append(a) or 7)
    monkeypatch.setattr(supabase, "decline", lambda *a: seen.append(a))
    base = f"/api/v1/requests/{ID}"
    assert client.post(f"{base}/ask", json={"question": "  "}, headers=AUTH).status_code == 422
    assert client.post(f"{base}/decline", json={}, headers=AUTH).status_code == 422
    assert client.post(f"{base}/ask", json={"question": "Who?"}, headers=AUTH).json() == {"info_id": 7}
    assert client.post(f"{base}/decline", json={"reason": "Too late"}, headers=AUTH).json() == {"ok": True}
    assert seen == [(ID, ID, "Who?"), (ID, ID, "Too late")]


def test_rule_becomes_409(client, monkeypatch):
    def no(*_):
        raise supabase.RuleError("over_budget")
    monkeypatch.setattr(supabase, "approve", no)
    r = client.post(APPROVE, json={}, headers=AUTH)
    assert (r.status_code, r.json()["detail"]) == (409, "over_budget")


def test_telegram_secret_and_duplicates(client, monkeypatch):
    url = "/api/v1/webhooks/telegram"
    assert client.post(url, json={"update_id": 1}).status_code == 403
    monkeypatch.setattr(supabase, "save_update", lambda *_: False)
    assert client.post(url, json={"update_id": 1}, headers=SECRET).json()["duplicate"] is True


def test_cron_secret(client, monkeypatch):
    for target, name in ((jobs, "run"), (reminders, "run"), (supabase, "close_due")):
        monkeypatch.setattr(target, name, lambda: 0)
    assert client.post("/api/v1/internal/run-jobs").status_code == 403
    assert client.post("/api/v1/internal/run-jobs", headers={"X-Cron-Secret": "test-cron-secret-1"}).status_code == 200
