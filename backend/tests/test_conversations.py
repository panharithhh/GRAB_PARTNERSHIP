"""Chat endpoints (test cases 7.7, 7.10, 7.12, 7.16). No real services are called."""
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services import supabase
from tests.fakedb import FakeDB

AUTH = {"Authorization": "Bearer good"}
A = "00000000-0000-0000-0000-00000000000a"
B = "00000000-0000-0000-0000-00000000000b"
PATH = f"/api/v1/conversations/{A}/messages"


def message(n, organizer, needs_reply=False, at="2026-12-20"):
    return {"id": n, "organizer_id": organizer, "sender": "organizer", "staff_id": None, "kind": "message", "body": f"m{n}",
            "needs_reply": needs_reply, "delivery": "sent", "created_at": at, "request_id": None}


@pytest.fixture
def db(monkeypatch):
    fake = FakeDB(
        conversations=[{"organizer_id": A, "archived_at": None, "quiet_until": None}, {"organizer_id": B, "archived_at": None}],
        organizers=[{"id": A, "contact_name": "Nary", "org_name": "Coast", "tg_chat_id": 1},
                    {"id": B, "contact_name": "Sok", "org_name": "Run", "tg_chat_id": 2}],
        messages=[message(1, A, needs_reply=True), message(2, B, at="2026-12-24")],
        settings=[{"id": 1, "quiet_hours": 24}],
    )
    monkeypatch.setattr(supabase, "db", lambda: fake)
    monkeypatch.setattr(supabase, "user_id_from_token", lambda t: "s1" if t == "good" else None)
    monkeypatch.setattr(supabase, "get_staff", lambda _: {"user_id": "s1", "display_name": "Dara", "role": "reviewer", "disabled_at": None})
    return fake


client = TestClient(app)


def test_waiting_chats_come_first(db):
    assert [c["name"] for c in client.get("/api/v1/conversations", headers=AUTH).json()] == ["Nary", "Sok"]


def test_reply_waits_to_be_sent_and_answers_the_question(db):
    assert client.post(PATH, json={"body": "Yes", "reply_to": 1}, headers=AUTH).status_code == 200
    saved = db.tables["messages"][-1]
    assert (saved["sender"], saved["staff_id"], saved["delivery"]) == ("staff", "s1", "waiting")
    assert db.tables["messages"][0]["needs_reply"] is False
    assert db.tables["conversations"][0]["quiet_until"]


def test_cannot_quote_another_organizer(db):
    assert client.post(PATH, json={"body": "Hi", "reply_to": 2}, headers=AUTH).status_code == 404
    assert len(db.tables["messages"]) == 2


@pytest.mark.parametrize("body", [{"body": ""}, {"body": "x" * 4001}, {"body": "Hi", "sender": "bot"}])
def test_bad_reply(db, body):
    assert client.post(PATH, json=body, headers=AUTH).status_code == 422


def test_sign_in_is_needed(db):
    assert client.get("/api/v1/conversations").status_code == 401
    assert client.post(PATH, json={"body": "Hi"}).status_code == 401


def test_names_in_the_chat(db):
    assert client.get(PATH, headers=AUTH).json()[0]["who"] == "Nary"
