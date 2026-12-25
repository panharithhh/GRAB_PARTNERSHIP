"""Checks that every outside service works with the keys in backend/.env.

    cd backend && .venv/bin/python -m scripts.check_services

It never prints a key. R2 gets one tiny test file, which is deleted again.
The AI checks use no tokens, so they are free.
"""
import sys
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import boto3
import httpx
from botocore.config import Config
from botocore.exceptions import ClientError
from pydantic import ValidationError

from app.config import Settings

BACKEND = "https://grab-partnership.onrender.com"


class Problem(Exception):
    """A message that is safe to print."""


def get(url: str, timeout: float = 20, **kwargs) -> dict | list:
    answer = httpx.get(url, timeout=timeout, **kwargs)
    if answer.status_code != 200:
        raise Problem(f"answered {answer.status_code}")
    return answer.json()


def check_r2(s: Settings) -> str:
    names = ("r2_account_id", "r2_access_key_id", "r2_secret_access_key", "r2_bucket")
    missing = [n.upper() for n in names if not getattr(s, n)]
    if missing:
        raise Problem("missing " + ", ".join(missing))
    r2 = boto3.client(
        "s3",
        endpoint_url=f"https://{s.r2_account_id}.r2.cloudflarestorage.com",
        aws_access_key_id=s.r2_access_key_id,
        aws_secret_access_key=s.r2_secret_access_key,
        region_name="auto",
        config=Config(connect_timeout=10, read_timeout=15, retries={"total_max_attempts": 2}),
    )
    file = {"Bucket": s.r2_bucket, "Key": f"health-check/{uuid4()}.txt"}
    text = b"health check"
    step = "save"
    try:
        r2.put_object(**file, Body=text)
        try:
            step = "read"
            same = r2.get_object(**file)["Body"].read() == text
        finally:
            r2.delete_object(**file)
        step = "delete"
        if r2.list_objects_v2(Bucket=s.r2_bucket, Prefix=file["Key"]).get("KeyCount"):
            raise Problem("the test file is still there after the delete")
    except ClientError as error:
        raise Problem(f"could not {step} a file: {error.response['Error']['Code']}") from None
    if not same:
        raise Problem("the file came back different")
    return "saved, read and deleted a test file"


def check_supabase(s: Settings) -> str:
    rows = get(
        f"{s.supabase_url}/rest/v1/bot_answers?select=id&limit=1",
        headers={"apikey": s.supabase_secret_key},
    )
    if not rows:
        raise Problem("connected, but the starting data is missing")
    return "read a table"


def check_telegram(s: Settings) -> str:
    info = get(f"https://api.telegram.org/bot{s.telegram_bot_token}/getWebhookInfo")["result"]
    if info["url"] != f"{BACKEND}/api/v1/webhooks/telegram":
        raise Problem("the bot is not connected to our backend")
    return f"connected to our backend, {info['pending_update_count']} messages waiting"


def check_gemini(s: Settings) -> str:
    if not s.gemini_api_key:
        raise Problem("missing GEMINI_API_KEY")
    get(
        "https://generativelanguage.googleapis.com/v1beta/models?pageSize=1",
        headers={"x-goog-api-key": s.gemini_api_key},
    )
    return "the key works"


def check_openrouter(s: Settings) -> str:
    if not s.openrouter_api_key:
        raise Problem("missing OPENROUTER_API_KEY")
    key = get(
        "https://openrouter.ai/api/v1/key",
        headers={"Authorization": f"Bearer {s.openrouter_api_key}"},
    )["data"]
    # this is the limit set on the key, not the credit left on the account
    if key.get("limit") is None:
        return "the key works, no spending limit set on it"
    return f"the key works, its own limit is ${key['limit']:.2f} (not your credit)"


def check_backend(s: Settings) -> str:
    # the free server sleeps, so the first answer can take a minute
    if get(f"{BACKEND}/health", timeout=75) != {"ok": True}:
        raise Problem("unexpected answer")
    return "online"


CHECKS = {
    "Cloudflare R2": check_r2,
    "Supabase": check_supabase,
    "Telegram": check_telegram,
    "Gemini": check_gemini,
    "OpenRouter": check_openrouter,
    "Render backend": check_backend,
}


def run(check, s: Settings) -> tuple[bool, str]:
    try:
        return True, check(s)
    except Problem as problem:
        return False, str(problem)
    except Exception as error:
        # only the type: the full text can hold a key, for example in the Telegram address
        return False, f"could not connect ({type(error).__name__})"


def main() -> int:
    try:
        s = Settings()
    except ValidationError as error:
        # only the names: the full text can show the values
        print("Check backend/.env:", ", ".join(str(e["loc"][0]).upper() for e in error.errors()))
        return 1
    with ThreadPoolExecutor(len(CHECKS)) as pool:
        results = list(pool.map(lambda check: run(check, s), CHECKS.values()))
    for name, (ok, text) in zip(CHECKS, results):
        print(f"{'OK  ' if ok else 'FAIL'}  {name:<15} {text}")
    return 0 if all(ok for ok, _ in results) else 1


if __name__ == "__main__":
    sys.exit(main())
