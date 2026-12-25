"""Private PDF storage in Cloudflare R2. Owner: FS3."""
import re
from functools import lru_cache
from uuid import UUID

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from app.config import settings

_UUID_RE = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
_PROPOSAL_KEY_RE = re.compile(rf"^proposals/{_UUID_RE}/{_UUID_RE}\.pdf$")

_R2_CONFIG = Config(connect_timeout=5, read_timeout=30, retries={"total_max_attempts": 2})


class StorageError(Exception):
    """A safe error that never includes R2 keys or secrets."""


def _validate_uuid(value: str, label: str) -> str:
    if not isinstance(value, str):
        raise StorageError(f"Invalid {label}")
    try:
        parsed = UUID(value)
    except ValueError:
        raise StorageError(f"Invalid {label}") from None
    return str(parsed)


def proposal_key(organizer_id: str, file_id: str) -> str:
    """Build the private R2 key from IDs only, never from an organizer filename."""
    org_id = _validate_uuid(organizer_id, "organizer_id")
    fid = _validate_uuid(file_id, "file_id")
    return f"proposals/{org_id}/{fid}.pdf"


def validate_r2_key(r2_key: str) -> str:
    """Accept only keys in the exact form proposals/{uuid}/{uuid}.pdf."""
    if not isinstance(r2_key, str) or _PROPOSAL_KEY_RE.fullmatch(r2_key) is None:
        raise StorageError("Invalid r2_key")
    return r2_key


def _bucket() -> str:
    s = settings()
    if not s.r2_bucket:
        raise StorageError("Missing R2_BUCKET")
    return s.r2_bucket


@lru_cache
def _client():
    s = settings()
    required = ("r2_account_id", "r2_access_key_id", "r2_secret_access_key", "r2_bucket")
    missing = [name.upper() for name in required if not getattr(s, name)]
    if missing:
        raise StorageError("Missing R2 settings: " + ", ".join(missing))
    return boto3.client(
        "s3",
        endpoint_url=f"https://{s.r2_account_id}.r2.cloudflarestorage.com",
        aws_access_key_id=s.r2_access_key_id,
        aws_secret_access_key=s.r2_secret_access_key,
        region_name="auto",
        config=_R2_CONFIG,
    )


def save_pdf(organizer_id: str, file_id: str, data: bytes) -> str:
    """Save a private PDF in R2 and return its r2_key."""
    key = proposal_key(organizer_id, file_id)
    bucket = _bucket()
    try:
        _client().put_object(
            Bucket=bucket,
            Key=key,
            Body=data,
            ContentType="application/pdf",
        )
    except ClientError as error:
        code = error.response.get("Error", {}).get("Code", "Unknown")
        raise StorageError(f"Could not save PDF ({code})") from None
    except BotoCoreError as error:
        raise StorageError(f"Could not save PDF ({type(error).__name__})") from None
    return key


def read_pdf(r2_key: str) -> bytes:
    """Read a private PDF from R2 using a validated r2_key."""
    key = validate_r2_key(r2_key)
    bucket = _bucket()
    try:
        response = _client().get_object(Bucket=bucket, Key=key)
        return response["Body"].read()
    except ClientError as error:
        code = error.response.get("Error", {}).get("Code", "Unknown")
        raise StorageError(f"Could not read PDF ({code})") from None
    except BotoCoreError as error:
        raise StorageError(f"Could not read PDF ({type(error).__name__})") from None
