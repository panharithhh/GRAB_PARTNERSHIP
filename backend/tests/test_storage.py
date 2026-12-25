import io

import pytest
from botocore.exceptions import ClientError

from app.config import settings
from app.services import storage

ORG_ID = "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee"
FILE_ID = "12345678-abcd-4ef0-89ab-cdef12345678"
EXPECTED_KEY = f"proposals/{ORG_ID}/{FILE_ID}.pdf"


class FakeR2Client:
    def __init__(self) -> None:
        self.objects: dict[tuple[str, str], dict] = {}

    def put_object(self, *, Bucket: str, Key: str, Body: bytes, ContentType: str) -> None:
        self.objects[(Bucket, Key)] = {"body": Body, "content_type": ContentType}

    def get_object(self, *, Bucket: str, Key: str) -> dict:
        entry = self.objects[(Bucket, Key)]
        return {"Body": io.BytesIO(entry["body"])}


@pytest.fixture(autouse=True)
def reset_storage(monkeypatch):
    monkeypatch.setenv("R2_ACCOUNT_ID", "test-account")
    monkeypatch.setenv("R2_ACCESS_KEY_ID", "test-access-key")
    monkeypatch.setenv("R2_SECRET_ACCESS_KEY", "test-secret-key")
    monkeypatch.setenv("R2_BUCKET", "test-bucket")
    orig_client = storage._client
    settings.cache_clear()
    orig_client.cache_clear()
    yield
    settings.cache_clear()
    orig_client.cache_clear()


def test_save_and_read_pdf_round_trip(monkeypatch):
    fake = FakeR2Client()
    monkeypatch.setattr(storage, "_client", lambda: fake)

    key = storage.save_pdf(ORG_ID, FILE_ID, b"%PDF-1.4")

    assert key == EXPECTED_KEY
    assert fake.objects[("test-bucket", EXPECTED_KEY)]["content_type"] == "application/pdf"
    assert storage.read_pdf(key) == b"%PDF-1.4"


@pytest.mark.parametrize(
    "bad_org,bad_file",
    [
        ("../other", FILE_ID),
        (ORG_ID, "../../secret.pdf"),
        ("my-event-proposal.pdf", FILE_ID),
        (ORG_ID, "not-a-uuid"),
        ("", FILE_ID),
    ],
)
def test_save_pdf_rejects_non_uuid_ids(monkeypatch, bad_org, bad_file):
    fake = FakeR2Client()
    monkeypatch.setattr(storage, "_client", lambda: fake)

    with pytest.raises(storage.StorageError):
        storage.save_pdf(bad_org, bad_file, b"%PDF")

    assert fake.objects == {}


@pytest.mark.parametrize(
    "bad_key",
    [
        f"proposals/{ORG_ID}/../{FILE_ID}.pdf",
        f"proposals/{ORG_ID}/organizer-name.pdf",
        f"other/{ORG_ID}/{FILE_ID}.pdf",
        f"proposals/{ORG_ID}/{FILE_ID}.txt",
        f"proposals/{ORG_ID.upper()}/{FILE_ID}.pdf",
        f"proposals/{ORG_ID}/{FILE_ID}.pdf\n",
        f"proposals/{ORG_ID}/{FILE_ID}.pdf/extra",
        "",
    ],
)
def test_read_pdf_rejects_invalid_r2_key(monkeypatch, bad_key):
    fake = FakeR2Client()
    monkeypatch.setattr(storage, "_client", lambda: fake)

    with pytest.raises(storage.StorageError):
        storage.read_pdf(bad_key)


def test_missing_r2_settings_raises_storage_error(monkeypatch):
    monkeypatch.setenv("R2_ACCOUNT_ID", "")
    monkeypatch.setenv("R2_BUCKET", "")
    settings.cache_clear()
    storage._client.cache_clear()

    with pytest.raises(storage.StorageError):
        storage.save_pdf(ORG_ID, FILE_ID, b"%PDF")


def test_client_error_is_wrapped_safely(monkeypatch):
    class FailingR2Client:
        def get_object(self, *, Bucket: str, Key: str) -> dict:
            raise ClientError(
                {"Error": {"Code": "NoSuchKey", "Message": "secret-access-key-value"}},
                "GetObject",
            )

    monkeypatch.setattr(storage, "_client", lambda: FailingR2Client())

    with pytest.raises(storage.StorageError) as exc_info:
        storage.read_pdf(EXPECTED_KEY)

    assert "NoSuchKey" in str(exc_info.value)
    assert "secret-access-key-value" not in str(exc_info.value)
    assert exc_info.value.__cause__ is None
