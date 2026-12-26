"""Notify an organizer or staff group about a request event. Owner: FS3.

Never show the organizer a score, the budget or a staff name.
Never log organizer names, phone numbers or message text.
"""
from typing import Any

from app.bot import buttons, draft_flow, group_alert, handlers, messages, offer_flow, store
from app.services import supabase

_TODO_BY_KIND = {
    "info_asked": "TODO FS3 2.4",
    "info_answered": "TODO FS3 2.4",
    "offer_ended": "TODO FS3 3.1",
    "closed": "TODO FS3 3.1",
    "still_interested": "TODO FS3 2.1",
}

_GROUP_OFFER_TEMPLATES = {
    "offer_accepted": messages.GROUP_OFFER_ACCEPTED,
    "offer_countered": messages.GROUP_COUNTER,
    "offer_declined": messages.GROUP_OFFER_DECLINED,
}

_SUPPORTED_KINDS = {
    "submitted",
    "approved",
    "staff_declined",
    "offer_sent",
    "offer_sent_again",
    *_GROUP_OFFER_TEMPLATES,
}


def _format_approved_amount(
    amount: Any,
    event: dict[str, Any],
    request: dict[str, Any],
) -> str:
    if amount is not None and float(amount) == 0:
        for candidate in (
            event.get("note"),
            request.get("agreed_includes"),
            request.get("support_note"),
        ):
            if isinstance(candidate, str) and candidate.strip():
                return candidate.strip()
    return draft_flow.format_usd(amount)


def tell_event(event_id: int) -> None:
    """Send the notification for one row in request_events."""
    event = store.get_request_event(event_id)
    if not event:
        return

    kind = event.get("kind")
    if kind == "submitted":
        # Confirm already sent RECEIVED.
        return

    if kind not in _SUPPORTED_KINDS:
        todo = _TODO_BY_KIND.get(str(kind), "TODO FS3 2.1/2.4/3.1")
        raise NotImplementedError(f"tell_event kind '{kind}' is not built yet ({todo})")

    request = store.get_request_by_id(event["request_id"])
    if not request:
        return

    if kind in _GROUP_OFFER_TEMPLATES:
        # Bot already answered the organizer; notify the staff group only.
        group_alert.send_event_alert(_GROUP_OFFER_TEMPLATES[kind], request["id"])
        return

    organizer_id = request["organizer_id"]
    organizer = store.get_organizer_by_id(organizer_id)
    if not organizer:
        return

    if kind in ("offer_sent", "offer_sent_again"):
        offer_id = event.get("offer_id")
        if not offer_id:
            return
        offer = store.get_offer_by_id(offer_id)
        if not offer or offer.get("status") != "open":
            return
        if store.has_offer_bot_message(offer_id):
            return

        end_date = offer_flow.format_end_date(offer["ends_at"])
        amount = float(offer["amount"])
        includes = str(offer.get("includes") or "").strip()
        if amount == 0:
            template = messages.OFFER_NO_MONEY if kind == "offer_sent" else messages.KEEP_OFFER_NO_MONEY
            text = template.format(includes=includes, event=request["name"], date=end_date)
        else:
            template = messages.OFFER if kind == "offer_sent" else messages.KEEP_OFFER
            text = template.format(
                amount=draft_flow.format_usd(amount),
                event=request["name"],
                includes=includes,
                date=end_date,
            )

        tg_msg_id = handlers._send_reply_id(
            organizer_id,
            organizer["tg_chat_id"],
            text,
            buttons.offer_keyboard(offer_id),
            request_id=request["id"],
            offer_id=offer_id,
            keep_waiting_on_error=True,
        )
        if tg_msg_id is not None:
            supabase.offer_delivered(offer_id)
        return

    if kind == "approved":
        amount = event.get("amount")
        amount_text = _format_approved_amount(amount, event, request)
        package_id = event.get("package_id")
        if package_id is not None:
            package = store.get_request_package(package_id, request["id"])
            if not package:
                raise LookupError("Approved package not found")
            headline = messages.APPROVED_PACKAGE.format(
                package=package["name"],
                amount=amount_text,
                event=request["name"],
            )
        else:
            headline = messages.APPROVED.format(
                event=request["name"],
                amount=amount_text,
            )

        contact_days = store.get_delivery_settings()["contact_days"]
        # Always use the phone saved on the request, not organizers.phone.
        contact_line = messages.CONTACT_SOON.format(
            days=contact_days,
            phone=request["phone"],
        )
        text = f"{headline}\n\n{contact_line}"
    else:
        reason = str(event.get("note") or request.get("end_reason") or "").strip()
        text = messages.DECLINED.format(event=request["name"], reason=reason)

    # Avoid sending the same decision message twice for this request.
    if store.has_request_bot_message(request["id"], text):
        return

    # Do not change conversations.step, conversations.data or any open draft.
    handlers._send_reply_id(
        organizer_id,
        organizer["tg_chat_id"],
        text,
        buttons.back_to_menu_keyboard(),
        request_id=request["id"],
        keep_waiting_on_error=True,
    )
