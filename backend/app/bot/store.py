"""Database reads and writes for the Telegram bot. Owner: FS3.

Uses db() from app.services.supabase without modifying supabase.py.
"""
from typing import Any

from app.services.supabase import db


def get_or_create_organizer(chat_id: int) -> dict[str, Any]:
    """Create the organizer row safely if it does not exist, then return it."""
    table = db().table("organizers")
    table.upsert({"tg_chat_id": chat_id}, on_conflict="tg_chat_id", ignore_duplicates=True).execute()
    rows = table.select("id,tg_chat_id,contact_name,org_name,phone").eq("tg_chat_id", chat_id).execute().data
    return rows[0]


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
    rows = table.select("organizer_id,step,data").eq("organizer_id", organizer_id).execute().data
    return rows[0]


def set_step(organizer_id: str, step: str) -> None:
    """Persist the organizer's current bot step."""
    db().table("conversations").update({"step": step}).eq("organizer_id", organizer_id).execute()


def has_proposals(organizer_id: str) -> bool:
    """True if the organizer has at least one submitted request."""
    rows = db().table("requests").select("id").eq("organizer_id", organizer_id).limit(1).execute().data
    return bool(rows)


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
