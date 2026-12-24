"""Telegram sends every message here. Owner: FS3"""
from fastapi import APIRouter, BackgroundTasks, Header, HTTPException, Request

from app.bot import handlers
from app.config import settings
from app.security import same_secret
from app.services import supabase

router = APIRouter(prefix="/webhooks", tags=["telegram"])


@router.post("/telegram")
async def telegram(request: Request, tasks: BackgroundTasks, x_telegram_bot_api_secret_token: str = Header(default="")) -> dict:
    if not same_secret(x_telegram_bot_api_secret_token, settings().telegram_webhook_secret):
        raise HTTPException(403)
    update = await request.json()
    if not isinstance(update.get("update_id"), int):
        raise HTTPException(400)
    if not supabase.save_update(update["update_id"]):
        return {"ok": True, "duplicate": True}
    # answer Telegram fast, then do the work
    tasks.add_task(handlers.handle, update)
    return {"ok": True}
