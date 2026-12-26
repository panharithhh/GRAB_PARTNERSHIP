"""Notify an organizer about a request decision. Owner: FS3.

Never show the organizer a score, the budget or a staff name.
Never log organizer names, phone numbers or message text.
"""
from typing import Any

from app.bot import buttons, draft_flow, handlers, messages, store

_TODO_BY_KIND = {
    "offer_sent": "TODO FS3 2.1",
    "offer_sent_again": "TODO FS3 2.1",
    "offer_accepted": "TODO FS3 2.1",
    "offer_countered": "TODO FS3 2.1",
    "offer_declined": "TODO FS3 2.1",
    "offer_ended": "TODO FS3 2.1",
    "still_interested": "TODO FS3 2.1",
    "info_asked": "TODO FS3 2.4",
    "info_answered": "TODO FS3 2.4",
    "closed": "TODO FS3 3.1",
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
    """Send the organizer notification for one row in request_events."""
    event = store.get_request_event(event_id)
    if not event:
        return

    kind = event.get("kind")
    if kind == "submitted":
        # Confirm already sent RECEIVED.
        return

    if kind not in ("approved", "staff_declined"):
        todo = _TODO_BY_KIND.get(str(kind), "TODO FS3 2.1/2.4/3.1")
        raise NotImplementedError(f"tell_event kind '{kind}' is not built yet ({todo})")

    request = store.get_request_by_id(event["request_id"])
    if not request:
        return

    organizer_id = request["organizer_id"]
    organizer = store.get_organizer_by_id(organizer_id)
    if not organizer:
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
