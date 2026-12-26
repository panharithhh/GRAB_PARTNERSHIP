"""Staff: chat with organizers. See docs/API.md. Owner: FS1"""
from datetime import datetime, timedelta, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field

from app.models.requests import Strict
from app.security import Staff, current_staff
from app.services import supabase

router = APIRouter(prefix="/conversations", tags=["chat"])


class ReplyIn(Strict):
    body: str = Field(min_length=1, max_length=4000)  # Telegram allows 4096
    reply_to: int | None = None


@router.get("")
def conversation_list(_: Staff = Depends(current_staff)) -> list[dict]:
    """Waiting first, then the newest."""
    messages = supabase.recent_messages()  # newest first
    open_ids = [c["organizer_id"] for c in supabase.conversations() if not c["archived_at"]]
    people = {o["id"]: o for o in supabase.rows_in("organizers", "id,contact_name,org_name", "id", open_ids)}
    items = []
    for organizer_id in open_ids:
        mine = [m for m in messages if m["organizer_id"] == organizer_id]
        if not mine:
            continue
        who = people.get(organizer_id) or {}
        items.append({"organizer_id": organizer_id, "name": who.get("contact_name"), "org": who.get("org_name"),
                      "waiting": any(m["needs_reply"] for m in mine), "last": mine[0]["body"], "at": mine[0]["created_at"]})
    items.sort(key=lambda i: i["at"], reverse=True)
    items.sort(key=lambda i: not i["waiting"])
    return items


@router.get("/{organizer_id}/messages")
def message_list(organizer_id: UUID, _: Staff = Depends(current_staff)) -> list[dict]:
    organizer = supabase.rows_in("organizers", "id,contact_name", "id", [str(organizer_id)])
    if not organizer:
        raise HTTPException(404, "not_found")
    rows = supabase.recent_messages(str(organizer_id))[::-1]
    staff_ids = list({m["staff_id"] for m in rows if m.get("staff_id")})
    names = {s["user_id"]: s["display_name"] for s in supabase.rows_in("staff", "user_id,display_name", "user_id", staff_ids)}

    def who(m):
        if m["sender"] == "staff":
            return names.get(m["staff_id"])
        return organizer[0]["contact_name"] if m["sender"] == "organizer" else "Bot"

    return [{"id": m["id"], "sender": m["sender"], "who": who(m), "kind": m["kind"], "body": m["body"],
             "needs_reply": m["needs_reply"], "delivery": m["delivery"], "at": m["created_at"]} for m in rows]


@router.post("/{organizer_id}/messages")
def reply(organizer_id: UUID, body: ReplyIn, staff: Staff = Depends(current_staff)) -> dict:
    organizer = str(organizer_id)
    if supabase.chat_id_of(organizer) is None:
        raise HTTPException(404, "not_found")
    answered = None
    if body.reply_to is not None:
        found = supabase.rows_in("messages", "id,organizer_id,request_id", "id", [body.reply_to])
        if not found or found[0]["organizer_id"] != organizer:  # never quote another organizer
            raise HTTPException(404, "not_found")
        answered = found[0]
    message_id = supabase.add_staff_message(organizer, staff.user_id, body.body, body.reply_to,
                                            answered["request_id"] if answered else None)
    if answered:
        supabase.mark_answered(answered["id"], staff.user_id)
    quiet = datetime.now(timezone.utc) + timedelta(hours=supabase.get_settings()["quiet_hours"])
    supabase.set_quiet_until(organizer, quiet.isoformat())
    return {"id": message_id}
