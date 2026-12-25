"""Admin pages. Every endpoint uses admin_only, see docs/API.md. Owner: FS1

Not built yet: inviting staff (POST /admin/staff) and the dashboard.
"""
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException

from app.models.admin import BotAnswerIn, ScoringIn, SettingsIn, StaffPatchIn
from app.security import Staff, admin_only
from app.services import supabase

router = APIRouter(prefix="/admin", tags=["admin"])


@router.put("/scoring")
def change_scoring(body: ScoringIn, staff: Staff = Depends(admin_only)) -> dict:
    """Adds a new rules version. Old requests keep their score."""
    return {"version": supabase.add_rules_version(body.model_dump(), staff.user_id)}


@router.put("/settings")
def change_settings(body: SettingsIn, staff: Staff = Depends(admin_only)) -> dict:
    supabase.update_settings(body.model_dump(), staff.user_id)
    return {"ok": True}


def _save_answer(fn, *args):
    try:
        return fn(*args)
    except supabase.RuleError as err:
        raise HTTPException(409, str(err)) from err


@router.get("/bot-answers")
def list_bot_answers(_: Staff = Depends(admin_only)) -> dict:
    return {"items": supabase.bot_answers()}


@router.post("/bot-answers")
def add_bot_answer(body: BotAnswerIn, staff: Staff = Depends(admin_only)) -> dict:
    return {"id": _save_answer(supabase.add_bot_answer, body.model_dump(), staff.user_id)}


@router.put("/bot-answers/{answer_id}")
def change_bot_answer(answer_id: int, body: BotAnswerIn, staff: Staff = Depends(admin_only)) -> dict:
    if not _save_answer(supabase.update_bot_answer, answer_id, body.model_dump(), staff.user_id):
        raise HTTPException(404, "not_found")
    return {"ok": True}


@router.delete("/bot-answers/{answer_id}")
def remove_bot_answer(answer_id: int, staff: Staff = Depends(admin_only)) -> dict:
    if not supabase.remove_bot_answer(answer_id, staff.user_id):
        raise HTTPException(404, "not_found")
    return {"ok": True}


@router.get("/bot-questions")
def list_bot_questions(_: Staff = Depends(admin_only)) -> dict:
    return {"items": supabase.open_bot_questions()}


@router.get("/staff")
def list_staff(_: Staff = Depends(admin_only)) -> dict:
    return {"items": supabase.staff_list()}


@router.patch("/staff/{user_id}")
def change_staff(user_id: UUID, body: StaffPatchIn, staff: Staff = Depends(admin_only)) -> dict:
    # an admin cannot lock themselves out, so there is always at least one admin
    if str(user_id) == staff.user_id and (body.role == "reviewer" or body.disabled):
        raise HTTPException(409, "move_not_allowed")
    if not supabase.update_staff(str(user_id), body.role, body.disabled, staff.user_id):
        raise HTTPException(404, "not_found")
    return {"ok": True}
