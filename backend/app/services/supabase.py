"""The only file that talks to the database. Other files call these functions."""
from datetime import datetime, timezone
from functools import lru_cache

import httpx
from postgrest.exceptions import APIError
from supabase import Client, create_client

from app.config import settings


class RuleError(Exception):
    """A business rule said no, for example over_budget or already_changed."""


RULES = {"not_found", "already_changed", "no_access", "details_missing", "date_has_passed", "choose_a_package", "no_packages",
         "over_budget", "use_approve", "no_last_offer", "offer_not_complete", "offer_closed", "no_counter", "counter_not_complete",
         "reason_missing", "request_is_confirmed", "move_not_allowed"}


@lru_cache
def db() -> Client:
    return create_client(settings().supabase_url, settings().supabase_secret_key)


def _rpc(name: str, args: dict):
    try:
        return db().rpc(name, args).execute().data
    except Exception as err:
        message = getattr(err, "message", "")
        if message in RULES:
            raise RuleError(message) from err
        raise


def user_id_from_token(token: str) -> str | None:
    """Ask Supabase Auth whether the sign-in is still valid."""
    r = httpx.get(
        f"{settings().supabase_url}/auth/v1/user",
        headers={"apikey": settings().supabase_secret_key, "Authorization": f"Bearer {token}"},
        timeout=10,
    )
    return r.json().get("id") if r.status_code == 200 else None


def get_staff(user_id: str) -> dict | None:
    rows = db().table("staff").select("user_id,display_name,role,disabled_at").eq("user_id", user_id).execute().data
    return rows[0] if rows else None


def save_update(update_id: int) -> bool:
    """False means Telegram sent this update before."""
    row = {"update_id": update_id}
    return bool(db().table("telegram_updates").upsert(row, on_conflict="update_id", ignore_duplicates=True).execute().data)


# Each step of the flow is one database function. It saves everything together, or nothing.
# Staff steps need p_staff. Organizer steps need the Telegram chat, so nobody can answer for another person.

def confirm_draft(draft_id: str, chat_id: int) -> str:
    return _rpc("confirm_draft", {"p_draft": draft_id, "p_chat": chat_id})


def approve(request_id: str, staff_id: str, package_id: int | None):
    return _rpc("approve_request", {"p_request": request_id, "p_staff": staff_id, "p_package": package_id})


def approve_counter(request_id: str, staff_id: str, offer_id: str):
    return _rpc("approve_counter", {"p_request": request_id, "p_staff": staff_id, "p_offer": offer_id})


def send_offer(request_id: str, staff_id: str, amount: int | None, includes: str | None, keep: bool = False):
    return _rpc("send_offer", {"p_request": request_id, "p_staff": staff_id, "p_amount": amount, "p_includes": includes, "p_keep": keep})


def ask_info(request_id: str, staff_id: str, question: str):
    return _rpc("ask_info", {"p_request": request_id, "p_staff": staff_id, "p_question": question})


def decline(request_id: str, staff_id: str, reason: str) -> None:
    _rpc("decline_request", {"p_request": request_id, "p_staff": staff_id, "p_reason": reason})


def offer_delivered(offer_id: str) -> str:
    """Call this when Telegram confirms the message. The 7 days start again from now."""
    return _rpc("offer_delivered", {"p_offer": offer_id})


def accept_offer(offer_id: str, chat_id: int):
    return _rpc("accept_offer", {"p_offer": offer_id, "p_chat": chat_id})


def decline_offer(offer_id: str, chat_id: int) -> None:
    _rpc("decline_offer", {"p_offer": offer_id, "p_chat": chat_id})


def counter_offer(offer_id: str, chat_id: int, amount: int, includes: str) -> None:
    _rpc("counter_offer", {"p_offer": offer_id, "p_chat": chat_id, "p_amount": amount, "p_includes": includes})


def answer_info(info_id: int, chat_id: int, text: str) -> None:
    _rpc("answer_info", {"p_info": info_id, "p_chat": chat_id, "p_text": text})


def still_interested(request_id: str, chat_id: int) -> None:
    _rpc("still_interested", {"p_request": request_id, "p_chat": chat_id})


def files_today(organizer_id: str) -> dict:
    """{"proposals": 1, "wrong": 0}, counted by the day in Cambodia."""
    data = _rpc("files_today", {"p_organizer": organizer_id})
    return data[0] if isinstance(data, list) else data


def close_due() -> int:
    """Ends old offers, and closes unanswered or past requests. Safe to call every minute."""
    return _rpc("close_due", {})


def clean_old() -> int:
    """Deletes Telegram updates and finished jobs older than 30 days. Once a day is enough."""
    return _rpc("clean_old", {})


# Admin pages. updated_by makes the database write the change into admin_log.

def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def add_rules_version(values: dict, staff_id: str) -> int:
    newest = db().table("rules_versions").select("low_score_below").order("version", desc=True).limit(1).execute().data[0]
    row = {**values, "low_score_below": newest["low_score_below"], "created_by": staff_id}
    return db().table("rules_versions").insert(row).execute().data[0]["version"]


def update_settings(values: dict, staff_id: str) -> None:
    db().table("settings").update({**values, "updated_by": staff_id, "updated_at": _now()}).eq("id", 1).execute()


def bot_answers() -> list[dict]:
    fields = "id,question,answer,other_words,show_as_button,position,updated_at"
    return db().table("bot_answers").select(fields).is_("removed_at", "null").order("position").order("id").execute().data


def _unique_question(query) -> list[dict]:
    try:
        return query.execute().data
    except APIError as err:
        if err.code == "23505":  # the same question is already there
            raise RuleError("already_exists") from err
        raise


def add_bot_answer(values: dict, staff_id: str) -> int:
    return _unique_question(db().table("bot_answers").insert({**values, "updated_by": staff_id}))[0]["id"]


def update_bot_answer(answer_id: int, values: dict, staff_id: str) -> bool:
    row = {**values, "updated_by": staff_id, "updated_at": _now()}
    return bool(_unique_question(db().table("bot_answers").update(row).eq("id", answer_id).is_("removed_at", "null")))


def remove_bot_answer(answer_id: int, staff_id: str) -> bool:
    """Hidden, not deleted."""
    row = {"removed_at": _now(), "updated_by": staff_id, "updated_at": _now()}
    return bool(db().table("bot_answers").update(row).eq("id", answer_id).is_("removed_at", "null").execute().data)


def open_bot_questions() -> list[dict]:
    """Questions the bot could not fully answer. No organizer details."""
    return (db().table("bot_questions").select("id,question,result,created_at").in_("result", ["unknown", "partly"])
            .is_("done_at", "null").order("created_at", desc=True).limit(100).execute().data)


def staff_list() -> list[dict]:
    fields = "user_id,email,display_name,role,joined_at,disabled_at"
    return db().table("staff").select(fields).order("display_name").execute().data


def update_staff(user_id: str, role: str | None, disabled: bool | None, staff_id: str) -> bool:
    row: dict = {"updated_by": staff_id}
    if role is not None:
        row["role"] = role
    if disabled is not None:
        row["disabled_at"] = _now() if disabled else None
    return bool(db().table("staff").update(row).eq("user_id", user_id).execute().data)
