"""Database reads and writes for the Telegram bot. Owner: FS3.

Uses db() from app.services.supabase without modifying supabase.py.
"""
from typing import Any

from app.services.supabase import db

DEFAULT_CITIES: tuple[str, ...] = (
    "Banteay Meanchey",
    "Battambang",
    "Kampong Cham",
    "Kampong Chhnang",
    "Kampong Speu",
    "Kampong Thom",
    "Kampot",
    "Kandal",
    "Kep",
    "Koh Kong",
    "Kratie",
    "Mondulkiri",
    "Oddar Meanchey",
    "Pailin",
    "Phnom Penh",
    "Preah Vihear",
    "Prey Veng",
    "Pursat",
    "Ratanakiri",
    "Siem Reap",
    "Sihanoukville",
    "Stung Treng",
    "Svay Rieng",
    "Takeo",
    "Tboung Khmum",
)

DEFAULT_EVENT_TYPES: tuple[str, ...] = (
    "Festival",
    "Concert",
    "Sports",
    "University",
    "Conference",
    "Exhibition",
    "Market",
    "Community",
)


def get_or_create_organizer(chat_id: int) -> dict[str, Any]:
    """Create the organizer row safely if it does not exist, then return it."""
    table = db().table("organizers")
    table.upsert({"tg_chat_id": chat_id}, on_conflict="tg_chat_id", ignore_duplicates=True).execute()
    rows = table.select("id,tg_chat_id,contact_name,org_name,phone").eq("tg_chat_id", chat_id).execute().data
    return rows[0]


def get_organizer_by_id(organizer_id: str) -> dict[str, Any] | None:
    """Fetch an organizer row by UUID."""
    rows = (
        db()
        .table("organizers")
        .select("id,tg_chat_id,contact_name,org_name,phone")
        .eq("id", organizer_id)
        .limit(1)
        .execute()
        .data
    )
    return rows[0] if rows else None


def update_organizer_contact(organizer_id: str, fields: dict[str, str]) -> dict[str, Any]:
    """Save newly provided contact fields on the organizer row."""
    allowed = {k: v for k, v in fields.items() if k in ("contact_name", "org_name", "phone") and v}
    rows = (
        db()
        .table("organizers")
        .update(allowed)
        .eq("id", organizer_id)
        .execute()
        .data
    )
    return rows[0] if rows else allowed


def get_or_create_conversation(organizer_id: str) -> dict[str, Any]:
    """Create the conversation row safely if it does not exist, then return it."""
    table = db().table("conversations")
    table.upsert({"organizer_id": organizer_id}, on_conflict="organizer_id", ignore_duplicates=True).execute()
    rows = table.select("organizer_id,step,data,quiet_until,busy_told_at").eq("organizer_id", organizer_id).execute().data
    return rows[0]


def set_step(organizer_id: str, step: str) -> None:
    """Persist the organizer's current bot step without touching conversations.data."""
    db().table("conversations").update({"step": step}).eq("organizer_id", organizer_id).execute()


def update_conversation(
    organizer_id: str,
    *,
    step: str | None = None,
    data_updates: dict[str, Any] | None = None,
    remove_keys: tuple[str, ...] = (),
) -> dict[str, Any]:
    """Update step and/or merge keys in conversations.data."""
    conv = get_or_create_conversation(organizer_id)
    current_data = conv.get("data") if isinstance(conv.get("data"), dict) else {}
    new_data = dict(current_data)
    for key in remove_keys:
        new_data.pop(key, None)
    if data_updates:
        new_data.update(data_updates)
    payload: dict[str, Any] = {"data": new_data}
    if step is not None:
        payload["step"] = step
    rows = db().table("conversations").update(payload).eq("organizer_id", organizer_id).execute().data
    return rows[0] if rows else {**conv, **payload}


def try_set_reading_state(
    organizer_id: str,
    file_id: str,
    *,
    media_group_id: str | None = None,
) -> bool:
    """Atomically set reading_file_id (and optional media_group_id) only if none is set."""
    conv = get_or_create_conversation(organizer_id)
    data = conv.get("data") if isinstance(conv.get("data"), dict) else {}
    if data.get("reading_file_id"):
        return False
    new_data = {**data, "reading_file_id": file_id}
    if media_group_id:
        new_data["reading_media_group_id"] = media_group_id
    else:
        new_data.pop("reading_media_group_id", None)
    rows = (
        db()
        .table("conversations")
        .update({"step": "reading", "data": new_data})
        .eq("organizer_id", organizer_id)
        .filter("data->>reading_file_id", "is", "null")
        .execute()
        .data
    )
    return bool(rows)


def try_mark_one_by_one_sent(organizer_id: str, media_group_id: str) -> bool:
    """Return True only the first time ONE_BY_ONE is marked for this media group."""
    conv = get_or_create_conversation(organizer_id)
    data = conv.get("data") if isinstance(conv.get("data"), dict) else {}
    if data.get("one_by_one_sent_group") == media_group_id:
        return False
    new_data = {**data, "one_by_one_sent_group": media_group_id}
    rows = (
        db()
        .table("conversations")
        .update({"data": new_data})
        .eq("organizer_id", organizer_id)
        .execute()
        .data
    )
    return bool(rows)


def try_mark_contact_group_sent(organizer_id: str, media_group_id: str) -> bool:
    """Return True only the first time CONTACT is sent for this media group."""
    conv = get_or_create_conversation(organizer_id)
    data = conv.get("data") if isinstance(conv.get("data"), dict) else {}
    if data.get("contact_sent_group") == media_group_id:
        return False
    new_data = {**data, "contact_sent_group": media_group_id}
    db().table("conversations").update({"step": "contact", "data": new_data}).eq("organizer_id", organizer_id).execute()
    return True


def claim_reading_file(organizer_id: str, file_id: str) -> bool:
    """Atomically clear reading_file_id only if it still equals file_id.

    Also clears media group, counter, and answer state, and resets step to 'menu' only if
    it was 'reading', 'counter', or 'answer'.
    """
    conv = get_or_create_conversation(organizer_id)
    data = conv.get("data") if isinstance(conv.get("data"), dict) else {}
    if data.get("reading_file_id") != file_id:
        return False
    remove = ("reading_file_id", "reading_media_group_id", "one_by_one_sent_group", "counter", "answer")
    new_data = {k: v for k, v in data.items() if k not in remove}
    rows = (
        db()
        .table("conversations")
        .update({"data": new_data})
        .eq("organizer_id", organizer_id)
        .filter("data->>reading_file_id", "eq", file_id)
        .execute()
        .data
    )
    if not rows:
        return False
    for old_step in ("reading", "counter", "answer"):
        db().table("conversations").update({"step": "menu"}).eq("organizer_id", organizer_id).eq("step", old_step).execute()
    return True


def create_proposal_file(
    *,
    file_id: str,
    organizer_id: str,
    r2_key: str,
    file_name: str,
    num_bytes: int,
    sha256: str,
) -> dict[str, Any]:
    """Insert a new waiting row in proposal_files."""
    row = {
        "id": file_id,
        "organizer_id": organizer_id,
        "r2_key": r2_key,
        "file_name": file_name,
        "bytes": num_bytes,
        "sha256": sha256,
        "state": "waiting",
    }
    return db().table("proposal_files").insert(row).execute().data[0]


def get_proposal_file(file_id: str) -> dict[str, Any] | None:
    """Fetch a proposal_files row by UUID."""
    rows = (
        db()
        .table("proposal_files")
        .select("id,organizer_id,r2_key,file_name,bytes,sha256,state,ai_result,created_at")
        .eq("id", file_id)
        .limit(1)
        .execute()
        .data
    )
    return rows[0] if rows else None


def get_read_proposal_job(file_id: str) -> dict[str, Any] | None:
    """Fetch the read_proposal job for a file_id, if one exists."""
    rows = (
        db()
        .table("processing_jobs")
        .select("id,state,started_at,created_at")
        .eq("unique_key", f"read_proposal:{file_id}")
        .limit(1)
        .execute()
        .data
    )
    return rows[0] if rows else None


def mark_proposal_file_failed(file_id: str) -> None:
    """Mark a proposal_files row as failed so it does not count toward daily limits."""
    db().table("proposal_files").update({"state": "failed"}).eq("id", file_id).execute()


def queue_read_proposal_job(file_id: str) -> dict[str, Any]:
    """Insert the read_proposal job with a unique key."""
    row = {
        "kind": "read_proposal",
        "unique_key": f"read_proposal:{file_id}",
        "input": {"file_id": file_id},
    }
    return db().table("processing_jobs").insert(row).execute().data[0]


def try_queue_read_proposal_job(file_id: str) -> bool:
    """Insert the read_proposal job only if its unique_key does not already exist."""
    row = {
        "kind": "read_proposal",
        "unique_key": f"read_proposal:{file_id}",
        "input": {"file_id": file_id},
    }
    rows = (
        db()
        .table("processing_jobs")
        .upsert(row, on_conflict="unique_key", ignore_duplicates=True)
        .execute()
        .data
    )
    return bool(rows)


def list_queued_files(organizer_id: str) -> list[dict[str, Any]]:
    """Return waiting proposal_files with no read_proposal job, excluding reading_file_id (oldest first)."""
    conv = get_or_create_conversation(organizer_id)
    data = conv.get("data") if isinstance(conv.get("data"), dict) else {}
    reading_id = data.get("reading_file_id")

    waiting = (
        db()
        .table("proposal_files")
        .select("id,organizer_id,file_name,created_at")
        .eq("organizer_id", organizer_id)
        .eq("state", "waiting")
        .order("created_at")
        .order("id")
        .execute()
        .data
    )
    candidates = [row for row in waiting if row.get("id") != reading_id]
    if not candidates:
        return []

    keys = [f"read_proposal:{row['id']}" for row in candidates]
    jobs = (
        db()
        .table("processing_jobs")
        .select("unique_key")
        .eq("kind", "read_proposal")
        .in_("unique_key", keys)
        .execute()
        .data
    )
    started_keys = {str(j.get("unique_key")) for j in jobs}
    return [row for row in candidates if f"read_proposal:{row['id']}" not in started_keys]


def drop_draft(draft_id: str) -> None:
    """Close an open draft before starting a replacement read."""
    db().table("drafts").update({"status": "dropped"}).eq("id", draft_id).execute()


def reopen_draft(draft_id: str) -> None:
    """Restore a dropped draft if queuing its replacement job failed."""
    db().table("drafts").update({"status": "open"}).eq("id", draft_id).execute()


def get_draft_by_file(file_id: str) -> dict[str, Any] | None:
    """Fetch a draft row by proposal file_id."""
    rows = (
        db()
        .table("drafts")
        .select("id,organizer_id,file_id,fields,missing,status")
        .eq("file_id", file_id)
        .limit(1)
        .execute()
        .data
    )
    return rows[0] if rows else None


def get_open_draft(organizer_id: str) -> dict[str, Any] | None:
    """Fetch the organizer's currently open draft, if any."""
    rows = (
        db()
        .table("drafts")
        .select("id,organizer_id,file_id,fields,missing,status")
        .eq("organizer_id", organizer_id)
        .eq("status", "open")
        .limit(1)
        .execute()
        .data
    )
    return rows[0] if rows else None


def update_draft(draft_id: str, fields: dict[str, Any], missing: list[str]) -> dict[str, Any]:
    """Persist updated fields and computed missing list on an open draft."""
    rows = (
        db()
        .table("drafts")
        .update({"fields": fields, "missing": missing})
        .eq("id", draft_id)
        .execute()
        .data
    )
    return rows[0] if rows else {"id": draft_id, "fields": fields, "missing": missing}


def get_active_lists() -> tuple[list[str], list[str]]:
    """Return (cities, event_types) from the newest rules_versions row, with safe fallbacks."""
    try:
        rows = db().table("rules_versions").select("version,cities,event_types").execute().data
    except Exception:
        rows = []
    if rows:
        latest = max(rows, key=lambda r: int(r.get("version") or 0))
        cities = latest.get("cities")
        event_types = latest.get("event_types")
        return (
            list(cities) if isinstance(cities, list) and cities else list(DEFAULT_CITIES),
            list(event_types) if isinstance(event_types, list) and event_types else list(DEFAULT_EVENT_TYPES),
        )
    return list(DEFAULT_CITIES), list(DEFAULT_EVENT_TYPES)


def has_proposals(organizer_id: str) -> bool:
    """True if the organizer has at least one submitted request."""
    rows = db().table("requests").select("id").eq("organizer_id", organizer_id).limit(1).execute().data
    return bool(rows)


def list_requests_for_organizer(organizer_id: str) -> list[dict[str, Any]]:
    """Fetch an organizer's newest 10 requests for My proposals (never score or staff name)."""
    return (
        db()
        .table("requests")
        .select("id,name,status,end_reason,submitted_at")
        .eq("organizer_id", organizer_id)
        .order("submitted_at", desc=True)
        .limit(10)
        .execute()
        .data
    )


def list_open_or_approved_requests(organizer_id: str) -> list[dict[str, Any]]:
    """Return open or approved requests owned by this organizer."""
    active_statuses = ["submitted", "info", "offered", "in_discussion", "expired", "approved"]
    return (
        db()
        .table("requests")
        .select("id,name,status")
        .eq("organizer_id", organizer_id)
        .in_("status", active_statuses)
        .order("submitted_at", desc=True)
        .execute()
        .data
    )


def list_bot_answers() -> list[dict[str, Any]]:
    """Return active saved bot answers ordered by position then id."""
    return (
        db()
        .table("bot_answers")
        .select("id,question,answer,other_words,show_as_button,position")
        .is_("removed_at", "null")
        .order("position")
        .order("id")
        .execute()
        .data
    )


def get_bot_answer(answer_id: int) -> dict[str, Any] | None:
    """Return one active bot_answers row by id."""
    rows = (
        db()
        .table("bot_answers")
        .select("id,question,answer,other_words,show_as_button,position")
        .eq("id", answer_id)
        .is_("removed_at", "null")
        .limit(1)
        .execute()
        .data
    )
    return rows[0] if rows else None


def questions_today(organizer_id: str) -> int:
    """Count bot_questions rows for this organizer today in Cambodia time."""
    from datetime import datetime
    from zoneinfo import ZoneInfo

    tz = ZoneInfo("Asia/Phnom_Penh")
    start_of_day = datetime.now(tz).replace(hour=0, minute=0, second=0, microsecond=0).isoformat()
    rows = (
        db()
        .table("bot_questions")
        .select("id")
        .eq("organizer_id", organizer_id)
        .gte("created_at", start_of_day)
        .execute()
        .data
    )
    return len(rows)


def save_bot_question(
    *,
    organizer_id: str,
    question: str,
    result: str,
    answer_ids: list[int] | None = None,
    sent_to_staff: bool = False,
) -> dict[str, Any]:
    """Insert a row in bot_questions and return it."""
    row = {
        "organizer_id": organizer_id,
        "question": question,
        "result": result,
        "answer_ids": list(answer_ids or []),
        "sent_to_staff": sent_to_staff,
    }
    return db().table("bot_questions").insert(row).execute().data[0]


def mark_bot_question_sent(bot_question_id: int, organizer_id: str) -> None:
    """Mark a bot_questions row owned by this organizer as sent_to_staff."""
    (
        db()
        .table("bot_questions")
        .update({"sent_to_staff": True})
        .eq("id", bot_question_id)
        .eq("organizer_id", organizer_id)
        .execute()
    )


def get_message_by_id(message_id: int) -> dict[str, Any] | None:
    """Fetch ownership, body and state fields for one message row."""
    rows = (
        db()
        .table("messages")
        .select("id,organizer_id,sender,request_id,body,needs_reply,handled_at")
        .eq("id", message_id)
        .limit(1)
        .execute()
        .data
    )
    return rows[0] if rows else None


def claim_message_for_staff(
    message_id: int,
    organizer_id: str,
    *,
    request_id: str | None = None,
    kind: str | None = None,
) -> bool:
    """Atomically flip needs_reply from false to true on this organizer's message."""
    payload: dict[str, Any] = {"needs_reply": True}
    if request_id is not None:
        payload["request_id"] = request_id
    if kind is not None:
        payload["kind"] = kind
    rows = (
        db()
        .table("messages")
        .update(payload)
        .eq("id", message_id)
        .eq("organizer_id", organizer_id)
        .eq("needs_reply", False)
        .execute()
        .data
    )
    return bool(rows)


def has_waiting_staff_message(organizer_id: str) -> bool:
    """True if this organizer already has an unhandled message waiting for staff."""
    rows = (
        db()
        .table("messages")
        .select("id")
        .eq("organizer_id", organizer_id)
        .eq("needs_reply", True)
        .is_("handled_at", "null")
        .limit(1)
        .execute()
        .data
    )
    return bool(rows)


def get_request_event(event_id: int) -> dict[str, Any] | None:
    """Fetch one row from request_events by id."""
    rows = (
        db()
        .table("request_events")
        .select("id,request_id,kind,amount,offer_id,package_id,note,created_at")
        .eq("id", event_id)
        .limit(1)
        .execute()
        .data
    )
    return rows[0] if rows else None


def get_request_by_id(request_id: str) -> dict[str, Any] | None:
    """Fetch the request fields needed for organizer notifications and staff group alerts."""
    rows = (
        db()
        .table("requests")
        .select("id,organizer_id,name,contact_name,org_name,phone,status,support_note,agreed_includes,end_reason")
        .eq("id", request_id)
        .limit(1)
        .execute()
        .data
    )
    return rows[0] if rows else None


def get_request_package(package_id: int, request_id: str) -> dict[str, Any] | None:
    """Fetch one package row belonging to the request."""
    rows = (
        db()
        .table("request_packages")
        .select("id,request_id,name,amount,includes")
        .eq("id", package_id)
        .eq("request_id", request_id)
        .limit(1)
        .execute()
        .data
    )
    return rows[0] if rows else None


def get_delivery_settings() -> dict[str, Any]:
    """Read contact_days and group_alerts from settings."""
    rows = (
        db()
        .table("settings")
        .select("contact_days,group_alerts")
        .eq("id", 1)
        .limit(1)
        .execute()
        .data
    )
    row = rows[0]
    return {"contact_days": int(row["contact_days"]), "group_alerts": bool(row["group_alerts"])}


def has_request_bot_message(request_id: str, body: str, *, since: str | None = None) -> bool:
    """True if a bot message with this exact body was saved for this request (optionally at or after since)."""
    query = (
        db()
        .table("messages")
        .select("id")
        .eq("request_id", request_id)
        .eq("sender", "bot")
        .eq("body", body)
    )
    if since is not None:
        query = query.gte("created_at", since)
    rows = query.limit(1).execute().data
    return bool(rows)


def get_info_request_by_id(info_id: int) -> dict[str, Any] | None:
    """Fetch one row from info_requests by id."""
    rows = (
        db()
        .table("info_requests")
        .select("id,request_id,question,asked_at,answered_at")
        .eq("id", info_id)
        .limit(1)
        .execute()
        .data
    )
    return rows[0] if rows else None


def find_open_info_request(request_id: str, question: str, asked_near: str | None = None) -> dict[str, Any] | None:
    """Find the unanswered info_requests row with this request and question closest to asked_near."""
    rows = (
        db()
        .table("info_requests")
        .select("id,request_id,question,asked_at,answered_at")
        .eq("request_id", request_id)
        .eq("question", question)
        .is_("answered_at", "null")
        .execute()
        .data
    )
    if not rows:
        return None
    if len(rows) == 1 or not asked_near:
        return rows[0]

    from datetime import datetime

    def _distance(row: dict[str, Any]) -> float:
        try:
            target = datetime.fromisoformat(str(asked_near).replace("Z", "+00:00"))
            actual = datetime.fromisoformat(str(row["asked_at"]).replace("Z", "+00:00"))
            return abs((actual - target).total_seconds())
        except (KeyError, ValueError):
            return float("inf")

    return min(rows, key=_distance)


def get_open_offer_for_request(request_id: str) -> dict[str, Any] | None:
    """Return the open offer for a request, if one exists."""
    rows = (
        db()
        .table("offers")
        .select("id,request_id,amount,includes,status,ends_at,delivered_at")
        .eq("request_id", request_id)
        .eq("status", "open")
        .limit(1)
        .execute()
        .data
    )
    return rows[0] if rows else None


def get_offer_by_id(offer_id: str) -> dict[str, Any] | None:
    """Fetch one row from offers by UUID."""
    rows = (
        db()
        .table("offers")
        .select("id,request_id,amount,includes,status,ends_at,delivered_at")
        .eq("id", offer_id)
        .limit(1)
        .execute()
        .data
    )
    return rows[0] if rows else None


def has_offer_bot_message(offer_id: str) -> bool:
    """True if an offer message from the bot was already saved for this offer."""
    rows = (
        db()
        .table("messages")
        .select("id")
        .eq("offer_id", offer_id)
        .eq("sender", "bot")
        .limit(1)
        .execute()
        .data
    )
    return bool(rows)


def get_offer_bot_tg_message_id(offer_id: str) -> int | None:
    """Return the Telegram message id of the bot's offer message, if sent."""
    rows = (
        db()
        .table("messages")
        .select("tg_message_id")
        .eq("offer_id", offer_id)
        .eq("sender", "bot")
        .limit(1)
        .execute()
        .data
    )
    if not rows:
        return None
    val = rows[0].get("tg_message_id")
    return val if isinstance(val, int) else None


def list_offer_bot_tg_message_ids(request_id: str, offer_id: str | None = None) -> list[int]:
    """Return all Telegram message ids for bot offer messages (including reminders)."""
    query = (
        db()
        .table("messages")
        .select("offer_id,tg_message_id")
        .eq("request_id", request_id)
        .eq("sender", "bot")
    )
    if offer_id is not None:
        query = query.eq("offer_id", offer_id)
    rows = query.execute().data
    ids: list[int] = []
    for row in rows:
        if offer_id is None and row.get("offer_id") is None:
            continue
        val = row.get("tg_message_id")
        if isinstance(val, int) and val not in ids:
            ids.append(val)
    return ids


def list_info_bot_tg_message_ids(request_id: str, question: str | None = None) -> list[int]:
    """Return all Telegram message ids for bot ASK_INFO and ASK_INFO_REMINDER messages."""
    from app.bot import messages

    ask_prefix = messages.ASK_INFO.split("{", 1)[0]
    remind_prefix = messages.ASK_INFO_REMINDER.split("{", 1)[0]
    rows = (
        db()
        .table("messages")
        .select("offer_id,body,tg_message_id")
        .eq("request_id", request_id)
        .eq("sender", "bot")
        .execute()
        .data
    )
    offer_open_prefix = messages.ASK_INFO_OFFER_OPEN.split("{", 1)[0]
    ids: list[int] = []
    for row in rows:
        if row.get("offer_id") is not None:
            continue
        body = str(row.get("body") or "")
        if not (body.startswith(ask_prefix) or body.startswith(remind_prefix)):
            continue
        if question is not None and not _body_is_for_question(body, question, offer_open_prefix):
            continue
        val = row.get("tg_message_id")
        if isinstance(val, int) and val not in ids:
            ids.append(val)
    return ids


def _body_is_for_question(body: str, question: str, offer_open_prefix: str) -> bool:
    """Exact match: the question is the whole part after the header, optionally followed by the offer-open line."""
    parts = body.split("\n\n", 1)
    if len(parts) != 2:
        return False
    rest = parts[1]
    if rest == question:
        return True
    tail = f"{question}\n\n"
    return rest.startswith(tail) and rest[len(tail):].startswith(offer_open_prefix)


# Only chat messages wait for a staff reply in the TEAM_BUSY sense.
CHAT_WAIT_KINDS = ("message", "typed_offer")


def list_waiting_staff_messages() -> list[dict[str, Any]]:
    """Return organizer chat messages (message, typed_offer) waiting for a staff reply."""
    return (
        db()
        .table("messages")
        .select("id,organizer_id,created_at")
        .eq("sender", "organizer")
        .eq("needs_reply", True)
        .in_("kind", list(CHAT_WAIT_KINDS))
        .is_("handled_at", "null")
        .execute()
        .data
    )


def has_waiting_chat_message(organizer_id: str) -> bool:
    """True if a chat message (message, typed_offer) from this organizer waits for staff."""
    rows = (
        db()
        .table("messages")
        .select("id")
        .eq("organizer_id", organizer_id)
        .eq("needs_reply", True)
        .in_("kind", list(CHAT_WAIT_KINDS))
        .is_("handled_at", "null")
        .limit(1)
        .execute()
        .data
    )
    return bool(rows)


def set_busy_told_at(organizer_id: str, at: str) -> None:
    """Save when TEAM_BUSY was sent for this organizer's current wait."""
    db().table("conversations").update({"busy_told_at": at}).eq("organizer_id", organizer_id).execute()


def has_budget_problem_message(request_id: str, offer_id: str) -> bool:
    """True if a budget_problem note was already saved for this offer."""
    rows = (
        db()
        .table("messages")
        .select("id")
        .eq("request_id", request_id)
        .eq("offer_id", offer_id)
        .eq("kind", "budget_problem")
        .limit(1)
        .execute()
        .data
    )
    return bool(rows)


def save_budget_problem_message(organizer_id: str, request_id: str, offer_id: str) -> None:
    """Save one staff alert message when accepting an offer fails with over_budget."""
    row = {
        "organizer_id": organizer_id,
        "request_id": request_id,
        "offer_id": offer_id,
        "sender": "organizer",
        "kind": "budget_problem",
        "body": "Tried to accept, but the budget is full",
        "needs_reply": True,
        "delivery": "sent",
    }
    db().table("messages").insert(row).execute()


def max_proposals_per_day() -> int:
    """Read settings.max_proposals_per_day from the database."""
    rows = db().table("settings").select("max_proposals_per_day").eq("id", 1).limit(1).execute().data
    return int(rows[0]["max_proposals_per_day"])


def save_message(
    *,
    organizer_id: str,
    sender: str,
    body: str,
    kind: str = "message",
    delivery: str = "sent",
    tg_message_id: int | None = None,
    request_id: str | None = None,
    offer_id: str | None = None,
    needs_reply: bool = False,
) -> dict[str, Any]:
    """Insert a row in messages and return it."""
    row: dict[str, Any] = {
        "organizer_id": organizer_id,
        "sender": sender,
        "kind": kind,
        "body": body,
        "delivery": delivery,
    }
    if tg_message_id is not None:
        row["tg_message_id"] = tg_message_id
    if request_id is not None:
        row["request_id"] = request_id
    if offer_id is not None:
        row["offer_id"] = offer_id
    if needs_reply:
        row["needs_reply"] = True
    return db().table("messages").insert(row).execute().data[0]


def mark_message_delivery(
    message_id: int,
    delivery: str,
    *,
    tg_message_id: int | None = None,
) -> None:
    """Update delivery status (and tg_message_id when sent) for a saved bot message."""
    fields: dict[str, Any] = {"delivery": delivery}
    if tg_message_id is not None:
        fields["tg_message_id"] = tg_message_id
    db().table("messages").update(fields).eq("id", message_id).execute()
