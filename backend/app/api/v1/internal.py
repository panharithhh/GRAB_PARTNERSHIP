"""Called every minute by pg_cron. Owner: FS1"""
from fastapi import APIRouter, Header, HTTPException

from app.config import settings
from app.security import same_secret
from app.services import jobs

router = APIRouter(prefix="/internal", tags=["internal"])


@router.post("/run-jobs")
def run_jobs(x_cron_secret: str = Header(default="")) -> dict:
    if not same_secret(x_cron_secret, settings().cron_secret):
        raise HTTPException(403)
    # TODO FS1 3.1: reminders, then supabase.close_due(). Once a day: supabase.clean_old()
    return {"ok": True, "jobs": jobs.run()}
