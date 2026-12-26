"""Send-only reminder helpers called by FS1's timer (services/reminders.py). Owner: FS3.

Never log organizer names, phone numbers or message text.
"""
from datetime import datetime, timedelta, timezone
import logging

from app.bot import buttons, draft_flow, handlers, messages, offer_flow, store

logger = logging.getLogger(__name__)

_CLOSED_REQUEST_STATUSES = {"closed", "approved", "declined"}
BUSY_AFTER = timedelta(minutes=5)


def _parse_ts(raw: str | None) -> datetime | None:
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def remind_offer(offer_id: str) -> bool:
    """Send OFFER_REMINDER with Accept/Counter/Decline buttons.

    Returns True if saved/sent, False if the offer is missing or not open.
    Raises on database errors. Does not change the organizer's step or draft.
    """
    offer = store.get_offer_by_id(offer_id)
    if not offer or offer.get("status") != "open":
        return False

    request = store.get_request_by_id(offer["request_id"])
    if not request:
        return False

    organizer = store.get_organizer_by_id(request["organizer_id"])
    if not organizer:
        return False

    amount = float(offer["amount"])
    includes = str(offer.get("includes") or "").strip()
    amount_text = includes if amount == 0 else draft_flow.format_usd(amount)
    end_date = offer_flow.format_end_date(offer["ends_at"])
    text = messages.OFFER_REMINDER.format(
        amount=amount_text,
        event=request["name"],
        date=end_date,
    )
    handlers._send_reply_id(
        organizer["id"],
        organizer["tg_chat_id"],
        text,
        buttons.offer_keyboard(offer_id),
        request_id=request["id"],
        offer_id=offer_id,
        keep_waiting_on_error=True,
    )
    return True


def remind_info(info_id: int) -> bool:
    """Send ASK_INFO_REMINDER + question with the Answer button.

    Returns True if saved/sent, False if answered or request closed/approved/declined.
    Raises on database errors. Does not change the organizer's step or draft.
    """
    info = store.get_info_request_by_id(info_id)
    if not info or info.get("answered_at") is not None:
        return False

    request = store.get_request_by_id(info["request_id"])
    if not request or request.get("status") in _CLOSED_REQUEST_STATUSES:
        return False

    organizer = store.get_organizer_by_id(request["organizer_id"])
    if not organizer:
        return False

    text = f"{messages.ASK_INFO_REMINDER.format(event=request['name'])}\n\n{info['question']}"
    handlers._send_reply_id(
        organizer["id"],
        organizer["tg_chat_id"],
        text,
        buttons.answer_keyboard(info_id),
        request_id=request["id"],
        keep_waiting_on_error=True,
    )
    return True


def tell_busy(organizer_id: str) -> bool:
    """Send TEAM_BUSY if this organizer has a message waiting for staff.

    Returns True if saved/sent, False if nothing is waiting or organizer is missing.
    Raises on database errors. Does not change the organizer's step or draft.
    """
    if not store.has_waiting_chat_message(organizer_id):
        return False

    organizer = store.get_organizer_by_id(organizer_id)
    if not organizer:
        return False

    handlers._send_reply_id(
        organizer_id,
        organizer["tg_chat_id"],
        messages.TEAM_BUSY,
        buttons.team_busy_keyboard(),
        keep_waiting_on_error=True,
    )
    return True


def tell_busy_due(now: datetime | None = None) -> int:
    """Send TEAM_BUSY once per wait to organizers waiting more than 5 minutes.

    Saves conversations.busy_told_at after sending. An error for one organizer
    does not stop the others.
    """
    ref_now = now or datetime.now(timezone.utc)
    if ref_now.tzinfo is None:
        ref_now = ref_now.replace(tzinfo=timezone.utc)

    oldest_by_org: dict[str, datetime] = {}
    for row in store.list_waiting_staff_messages():
        org_id = row.get("organizer_id")
        created_at = _parse_ts(row.get("created_at"))
        if not isinstance(org_id, str) or created_at is None:
            continue
        prev = oldest_by_org.get(org_id)
        if prev is None or created_at < prev:
            oldest_by_org[org_id] = created_at

    sent_count = 0
    for org_id, oldest_at in oldest_by_org.items():
        if ref_now - oldest_at <= BUSY_AFTER:
            continue
        try:
            conv = store.get_or_create_conversation(org_id)
            busy_told = _parse_ts(conv.get("busy_told_at"))
            if busy_told is not None and busy_told >= oldest_at:
                continue
            if tell_busy(org_id):
                store.set_busy_told_at(org_id, ref_now.isoformat())
                sent_count += 1
        except Exception as error:
            logger.warning("tell_busy_due failed: %s", type(error).__name__)
    return sent_count
