"""Called every minute by pg_cron. Owner: FS1"""
from datetime import datetime
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Header, HTTPException

from app.config import settings
from app.security import same_secret
from app.services import jobs, reminders, supabase

router = APIRouter(prefix="/internal", tags=["internal"])


@router.post("/run-jobs")
def run_jobs(x_cron_secret: str = Header(default="")) -> dict:
    if not same_secret(x_cron_secret, settings().cron_secret):
        raise HTTPException(403)
    supabase.close_due()
    reminders.run()
    now = datetime.now(ZoneInfo("Asia/Phnom_Penh"))
    if (now.hour, now.minute) == (3, 0):  # once a day
        supabase.clean_old()
    return {"ok": True, "jobs": jobs.run()}
