"""Opening the PDF (test cases 4.1, 10.11). No real services are called."""
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services import storage, supabase

PATH = "/api/v1/requests/00000000-0000-0000-0000-00000000000a/file"
AUTH = {"Authorization": "Bearer good"}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(supabase, "user_id_from_token", lambda t: "s1" if t == "good" else None)
    monkeypatch.setattr(supabase, "get_staff", lambda _: {"user_id": "s1", "display_name": "Dara", "role": "reviewer", "disabled_at": None})
    monkeypatch.setattr(supabase, "get_request", lambda _: {"file_id": "f1"})
    monkeypatch.setattr(supabase, "get_file", lambda _: {"r2_key": "k", "file_name": 'bad"\r\nname.pdf', "ai_result": None})
    monkeypatch.setattr(storage, "read_pdf", lambda _: b"%PDF-1.4 test")
    return TestClient(app)


def test_staff_get_the_pdf(client):
    r = client.get(PATH, headers=AUTH)
    assert (r.status_code, r.content, r.headers["content-type"]) == (200, b"%PDF-1.4 test", "application/pdf")
    assert r.headers["content-disposition"] == "inline; filename*=UTF-8''bad%22%0D%0Aname.pdf"
    assert "no-store" in r.headers["cache-control"]


def test_signed_out_gets_401(client):
    assert client.get(PATH).status_code == 401


def test_no_such_request(client, monkeypatch):
    monkeypatch.setattr(supabase, "get_request", lambda _: None)
    assert client.get(PATH, headers=AUTH).status_code == 404


def test_storage_is_down(client, monkeypatch):
    def down(_):
        raise storage.StorageError("x")

    monkeypatch.setattr(storage, "read_pdf", down)
    assert client.get(PATH, headers=AUTH).status_code == 502
