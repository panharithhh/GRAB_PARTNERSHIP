"""Notify an organizer or staff group about a request event. Owner: FS3.

Never show the organizer a score, the budget or a staff name.
Never log organizer names, phone numbers or message text.
"""
from typing import Any

from app.bot import buttons, draft_flow, group_alert, handlers, messages, offer_flow, store
from app.services import supabase

_GROUP_OFFER_TEMPLATES = {
    "offer_accepted": messages.GROUP_OFFER_ACCEPTED,
    "offer_countered": messages.GROUP_COUNTER,
    "offer_declined": messages.GROUP_OFFER_DECLINED,
    "info_answered": messages.GROUP_INFO_ANSWERED,
    "still_interested": messages.GROUP_STILL_INTERESTED,
}

_SUPPORTED_KINDS = {
    "submitted",
    "approved",
    "staff_declined",
    "offer_sent",
    "offer_sent_again",
    "info_asked",
    "offer_ended",
    "closed",
    *_GROUP_OFFER_TEMPLATES,
}

_CLOSED_REASON_TEMPLATES = {
    "The event date has passed": messages.DATE_PASSED,
    "No answer to our question": messages.ASK_INFO_CLOSED,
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


def _is_idle_at_menu(organizer_id: str) -> bool:
    conv = store.get_or_create_conversation(organizer_id)
    if (conv.get("step") or "menu") != "menu":
        return False
    data = conv.get("data") if isinstance(conv.get("data"), dict) else {}
    if data.get("reading_file_id") or data.get("counter") or data.get("answer"):
        return False
    return not store.get_open_draft(organizer_id)


def _stop_counter_for_offer_or_request(
    organizer_id: str,
    chat_id: int,
    *,
    offer_id: str | None = None,
    request_id: str | None = None,
) -> None:
    conv = store.get_or_create_conversation(organizer_id)
    data = conv.get("data") if isinstance(conv.get("data"), dict) else {}
    counter = data.get("counter")
    if not isinstance(counter, dict):
        return
    counter_offer_id = counter.get("offer_id")
    matches = False
    if offer_id is not None and counter_offer_id == offer_id:
        matches = True
    elif request_id is not None and isinstance(counter_offer_id, str):
        offer = store.get_offer_by_id(counter_offer_id)
        if offer is not None and offer.get("request_id") == request_id:
            matches = True
    if not matches:
        return
    offer_flow._safe_remove_buttons(chat_id, counter.get("check_message_id"))
    step = "menu" if conv.get("step") == "counter" else None
    store.update_conversation(organizer_id, step=step, remove_keys=("counter",))


def _stop_answer_for_request(organizer_id: str, chat_id: int, request_id: str) -> None:
    conv = store.get_or_create_conversation(organizer_id)
    data = conv.get("data") if isinstance(conv.get("data"), dict) else {}
    answer = data.get("answer")
    if not isinstance(answer, dict) or not isinstance(answer.get("info_id"), int):
        return
    info = store.get_info_request_by_id(answer["info_id"])
    if info is None or info.get("request_id") != request_id:
        return
    offer_flow._safe_remove_buttons(chat_id, answer.get("question_message_id"))
    step = "menu" if conv.get("step") == "answer" else None
    store.update_conversation(organizer_id, step=step, remove_keys=("answer",))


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
        raise NotImplementedError(f"tell_event kind '{kind}' is not built yet")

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

    if kind == "offer_ended":
        text = messages.OFFER_ENDED.format(event=request["name"])
        offer_id = event.get("offer_id")
        if not store.has_request_bot_message(request["id"], text, since=event.get("created_at")):
            handlers._send_reply_id(
                organizer_id,
                organizer["tg_chat_id"],
                text,
                buttons.offer_ended_keyboard(request["id"]),
                request_id=request["id"],
                keep_waiting_on_error=True,
            )
            offer_flow.remove_all_offer_buttons(
                organizer["tg_chat_id"],
                request["id"],
                offer_id=offer_id,
            )
            _stop_counter_for_offer_or_request(
                organizer_id,
                organizer["tg_chat_id"],
                offer_id=offer_id,
                request_id=request["id"],
            )
        group_alert.send_event_alert(messages.GROUP_OFFER_ENDED, request["id"])
        return

    if kind == "closed":
        note = str(event.get("note") or "").strip()
        template = _CLOSED_REASON_TEMPLATES.get(note)
        if template is None:
            raise ValueError(f"Unknown closed reason note: {note!r}")
        text = template.format(event=request["name"])
        if not store.has_request_bot_message(request["id"], text, since=event.get("created_at")):
            handlers._send_reply_id(
                organizer_id,
                organizer["tg_chat_id"],
                text,
                buttons.back_to_menu_keyboard(),
                request_id=request["id"],
                keep_waiting_on_error=True,
            )
            offer_flow.remove_all_offer_buttons(organizer["tg_chat_id"], request["id"])
            for msg_id in store.list_info_bot_tg_message_ids(request["id"]):
                offer_flow._safe_remove_buttons(organizer["tg_chat_id"], msg_id)
            _stop_counter_for_offer_or_request(
                organizer_id,
                organizer["tg_chat_id"],
                request_id=request["id"],
            )
            _stop_answer_for_request(organizer_id, organizer["tg_chat_id"], request["id"])
        group_alert.send_event_alert(messages.GROUP_CLOSED, request["id"])
        return

    if kind == "info_asked":
        # TODO FS3 3.1: the info reminder must have the "✍️ Answer" button.
        question = str(event.get("note") or "").strip()
        info = store.find_open_info_request(request["id"], question, event.get("created_at"))
        if not info:
            return

        text = messages.ASK_INFO.format(event=request["name"], question=info["question"])
        open_offer = store.get_open_offer_for_request(request["id"])
        if open_offer:
            end_date = offer_flow.format_end_date(open_offer["ends_at"])
            text = f"{text}\n\n{messages.ASK_INFO_OFFER_OPEN.format(date=end_date)}"

        if store.has_request_bot_message(request["id"], text, since=event.get("created_at")):
            return

        tg_msg_id = handlers._send_reply_id(
            organizer_id,
            organizer["tg_chat_id"],
            text,
            buttons.answer_keyboard(info["id"]),
            request_id=request["id"],
            keep_waiting_on_error=True,
        )
        if _is_idle_at_menu(organizer_id):
            store.update_conversation(
                organizer_id,
                step="answer",
                data_updates={"answer": {"info_id": info["id"], "question_message_id": tg_msg_id}},
            )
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
    if store.has_request_bot_message(request["id"], text, since=event.get("created_at")):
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
