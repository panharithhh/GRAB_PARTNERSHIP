"""Telegram flow for accepting, declining and countering offers. Owner: FS3.

Never log organizer names, phone numbers or message text.
"""
from datetime import datetime
import logging
from typing import Any, Callable

from app.bot import buttons, messages, parse_answers, store
from app.services import supabase, telegram
from app.services.telegram import TelegramError

logger = logging.getLogger(__name__)

SendFn = Callable[[str, int, str, list[list[dict[str, str]]] | None], int | None]

_ALREADY_DECIDED_STATUSES = {"accepted", "declined", "countered"}


def format_end_date(raw_ends_at: str) -> str:
    """Format an offer ends_at timestamp as e.g. '2 January 2027' in Cambodia time."""
    dt = datetime.fromisoformat(str(raw_ends_at).replace("Z", "+00:00"))
    local_dt = dt.astimezone(parse_answers.CAMBODIA_TZ)
    return f"{local_dt.day} {local_dt.strftime('%B %Y')}"


def _safe_remove_buttons(chat_id: int, message_id: int | None) -> None:
    if isinstance(message_id, int):
        try:
            telegram.remove_buttons(chat_id, message_id)
        except TelegramError:
            pass


def remove_all_offer_buttons(
    chat_id: int,
    request_id: str | None,
    *,
    offer_id: str | None = None,
    extra_ids: tuple[int | None, ...] = (),
) -> None:
    """Remove buttons from every offer message (including reminders) plus extra message IDs."""
    seen: set[int] = set()
    candidates: list[int | None] = list(extra_ids)
    if request_id is not None:
        candidates.extend(store.list_offer_bot_tg_message_ids(request_id, offer_id=offer_id))
    elif offer_id is not None:
        candidates.append(store.get_offer_bot_tg_message_id(offer_id))
    for msg_id in candidates:
        if isinstance(msg_id, int) and msg_id not in seen:
            seen.add(msg_id)
            _safe_remove_buttons(chat_id, msg_id)


def _offer_owned_by_chat(offer_id: str, chat_id: int) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    offer = store.get_offer_by_id(offer_id)
    if not offer:
        return None, None
    request = store.get_request_by_id(offer["request_id"])
    if not request:
        return None, None
    organizer = store.get_organizer_by_id(request["organizer_id"])
    if not organizer or organizer.get("tg_chat_id") != chat_id:
        return None, None
    return offer, request


def _clear_counter_if_matches(organizer_id: str, conversation: dict[str, Any], offer_id: str) -> None:
    data = conversation.get("data") if isinstance(conversation.get("data"), dict) else {}
    counter = data.get("counter")
    if isinstance(counter, dict) and counter.get("offer_id") == offer_id:
        step = "menu" if conversation.get("step") == "counter" else None
        store.update_conversation(organizer_id, step=step, remove_keys=("counter",))


def _clear_counter_state(organizer_id: str, conversation: dict[str, Any]) -> None:
    data = conversation.get("data") if isinstance(conversation.get("data"), dict) else {}
    if "counter" in data or conversation.get("step") == "counter":
        step = "menu" if conversation.get("step") == "counter" else None
        store.update_conversation(organizer_id, step=step, remove_keys=("counter",))


def _handle_closed_or_missing(
    offer_id: str,
    organizer_id: str,
    chat_id: int,
    message_id: int | None,
    conversation: dict[str, Any],
    send_fn: SendFn,
) -> None:
    _safe_remove_buttons(chat_id, message_id)
    offer, _ = _offer_owned_by_chat(offer_id, chat_id)
    if offer is not None:
        remove_all_offer_buttons(chat_id, offer["request_id"], offer_id=offer_id, extra_ids=(message_id,))
        _clear_counter_if_matches(organizer_id, conversation, offer_id)
        if offer.get("status") in _ALREADY_DECIDED_STATUSES:
            # Second tap on an offer this organizer already decided: silent cleanup only.
            return
    send_fn(organizer_id, chat_id, messages.OFFER_CLOSED, buttons.back_to_menu_keyboard())


def _show_open_draft_menu_if_any(organizer_id: str, chat_id: int, send_fn: SendFn) -> None:
    if store.get_open_draft(organizer_id):
        has_proposals = store.has_proposals(organizer_id)
        send_fn(
            organizer_id,
            chat_id,
            messages.MENU,
            buttons.menu_keyboard(has_proposals, has_open_draft=True),
        )


def _counter_prompt_text(counter: dict[str, Any]) -> tuple[str, list[list[dict[str, str]]]]:
    offer_id = counter["offer_id"]
    amount = counter.get("amount")
    includes = counter.get("includes")
    if amount is not None and isinstance(includes, str) and includes.strip():
        amount_label = "No money" if int(amount) == 0 else f"${int(amount):,}"
        return (
            messages.COUNTER_CHECK.format(amount=amount_label, includes=includes.strip()),
            buttons.counter_check_keyboard(offer_id),
        )
    if amount is None and not includes:
        return messages.COUNTER_ASK, buttons.keep_offer_keyboard(offer_id)
    if amount is None:
        return messages.COUNTER_AMOUNT, buttons.keep_offer_keyboard(offer_id)
    return messages.COUNTER_INCLUDES, buttons.keep_offer_keyboard(offer_id)


def repeat_counter_prompt(
    organizer_id: str,
    chat_id: int,
    conversation: dict[str, Any],
    send_fn: SendFn,
) -> None:
    data = conversation.get("data") if isinstance(conversation.get("data"), dict) else {}
    counter = data.get("counter")
    if not isinstance(counter, dict) or not counter.get("offer_id"):
        send_fn(organizer_id, chat_id, messages.COUNTER_ASK, buttons.back_to_menu_keyboard())
        return
    text, markup = _counter_prompt_text(counter)
    is_check = (
        counter.get("amount") is not None
        and isinstance(counter.get("includes"), str)
        and bool(counter["includes"].strip())
    )
    old_check_id = counter.get("check_message_id")
    if is_check and isinstance(old_check_id, int):
        _safe_remove_buttons(chat_id, old_check_id)
    sent_id = send_fn(organizer_id, chat_id, text, markup)
    if is_check and sent_id is not None:
        updated_counter = {**counter, "check_message_id": sent_id}
        store.update_conversation(organizer_id, data_updates={"counter": updated_counter})


def handle_accept(
    offer_id: str,
    organizer_id: str,
    chat_id: int,
    message_id: int | None,
    conversation: dict[str, Any],
    send_fn: SendFn,
) -> None:
    try:
        supabase.accept_offer(offer_id, chat_id)
    except supabase.RuleError as err:
        reason = str(err)
        if reason == "over_budget":
            offer, request = _offer_owned_by_chat(offer_id, chat_id)
            if request is not None and not store.has_budget_problem_message(request["id"], offer_id):
                store.save_budget_problem_message(organizer_id, request["id"], offer_id)
            send_fn(organizer_id, chat_id, messages.OFFER_NO_BUDGET, buttons.back_to_menu_keyboard())
            return
        if reason in ("offer_closed", "already_changed", "not_found"):
            _handle_closed_or_missing(offer_id, organizer_id, chat_id, message_id, conversation, send_fn)
            return
        raise

    offer = store.get_offer_by_id(offer_id)
    request = store.get_request_by_id(offer["request_id"]) if offer else None
    remove_all_offer_buttons(
        chat_id,
        offer["request_id"] if offer else None,
        offer_id=offer_id,
        extra_ids=(message_id,),
    )
    _clear_counter_if_matches(organizer_id, conversation, offer_id)
    phone = request["phone"] if request else ""
    contact_days = store.get_delivery_settings()["contact_days"]
    text = f"{messages.THANK_YOU} {messages.CONTACT_SOON.format(days=contact_days, phone=phone)}"
    send_fn(organizer_id, chat_id, text, buttons.back_to_menu_keyboard())


def handle_decline_prompt(
    offer_id: str,
    organizer_id: str,
    chat_id: int,
    message_id: int | None,
    conversation: dict[str, Any],
    send_fn: SendFn,
) -> None:
    offer, request = _offer_owned_by_chat(offer_id, chat_id)
    if not offer or not request or offer.get("status") != "open":
        _handle_closed_or_missing(offer_id, organizer_id, chat_id, message_id, conversation, send_fn)
        return
    # Keep the original offer buttons intact in case they tap "Keep the offer".
    send_fn(
        organizer_id,
        chat_id,
        messages.OFFER_SURE.format(event=request["name"]),
        buttons.decline_confirm_keyboard(offer_id),
    )


def handle_decline_yes(
    offer_id: str,
    organizer_id: str,
    chat_id: int,
    message_id: int | None,
    conversation: dict[str, Any],
    send_fn: SendFn,
) -> None:
    try:
        supabase.decline_offer(offer_id, chat_id)
    except supabase.RuleError as err:
        if str(err) in ("offer_closed", "already_changed", "not_found"):
            _handle_closed_or_missing(offer_id, organizer_id, chat_id, message_id, conversation, send_fn)
            return
        raise

    offer = store.get_offer_by_id(offer_id)
    remove_all_offer_buttons(
        chat_id,
        offer["request_id"] if offer else None,
        offer_id=offer_id,
        extra_ids=(message_id,),
    )
    _clear_counter_if_matches(organizer_id, conversation, offer_id)
    send_fn(organizer_id, chat_id, messages.OFFER_DECLINED, buttons.back_to_menu_keyboard())


def handle_keep_offer(
    offer_id: str,
    organizer_id: str,
    chat_id: int,
    message_id: int | None,
    conversation: dict[str, Any],
    send_fn: SendFn,
) -> None:
    # Remove buttons from the confirmation/check message, leaving the original offer message open.
    orig_msg_id = store.get_offer_bot_tg_message_id(offer_id)
    if message_id != orig_msg_id:
        _safe_remove_buttons(chat_id, message_id)

    offer, _ = _offer_owned_by_chat(offer_id, chat_id)
    if not offer or offer.get("status") != "open":
        _handle_closed_or_missing(offer_id, organizer_id, chat_id, message_id, conversation, send_fn)
        return

    _clear_counter_state(organizer_id, conversation)
    kept_text = messages.OFFER_KEPT.format(date=format_end_date(offer["ends_at"]))
    if store.get_open_draft(organizer_id):
        send_fn(organizer_id, chat_id, kept_text, None)
        _show_open_draft_menu_if_any(organizer_id, chat_id, send_fn)
    else:
        send_fn(organizer_id, chat_id, kept_text, buttons.back_to_menu_keyboard())


def handle_counter_start(
    offer_id: str,
    organizer_id: str,
    chat_id: int,
    message_id: int | None,
    conversation: dict[str, Any],
    send_fn: SendFn,
) -> None:
    offer, _ = _offer_owned_by_chat(offer_id, chat_id)
    if not offer or offer.get("status") != "open":
        _handle_closed_or_missing(offer_id, organizer_id, chat_id, message_id, conversation, send_fn)
        return

    orig_msg_id = store.get_offer_bot_tg_message_id(offer_id)
    if message_id is not None and orig_msg_id is not None and message_id != orig_msg_id:
        _safe_remove_buttons(chat_id, message_id)

    data = conversation.get("data") if isinstance(conversation.get("data"), dict) else {}
    existing_counter = data.get("counter")
    if isinstance(existing_counter, dict) and isinstance(existing_counter.get("check_message_id"), int):
        _safe_remove_buttons(chat_id, existing_counter["check_message_id"])

    counter_state = {
        "offer_id": offer_id,
        "amount": None,
        "includes": None,
        "check_message_id": None,
        "offer_message_id": orig_msg_id or message_id,
    }
    store.update_conversation(organizer_id, step="counter", data_updates={"counter": counter_state})
    send_fn(organizer_id, chat_id, messages.COUNTER_ASK, buttons.keep_offer_keyboard(offer_id))


def start_counter_from_typed_offer(
    offer_id: str,
    organizer_id: str,
    chat_id: int,
    typed_text: str,
    conversation: dict[str, Any],
    send_fn: SendFn,
) -> bool:
    """Start the counter flow from a typed offer message. Returns False if the offer is no longer open."""
    offer, _ = _offer_owned_by_chat(offer_id, chat_id)
    if not offer or offer.get("status") != "open":
        return False

    orig_msg_id = store.get_offer_bot_tg_message_id(offer_id)
    data = conversation.get("data") if isinstance(conversation.get("data"), dict) else {}
    existing_counter = data.get("counter")
    if isinstance(existing_counter, dict) and isinstance(existing_counter.get("check_message_id"), int):
        _safe_remove_buttons(chat_id, existing_counter["check_message_id"])

    send_fn(organizer_id, chat_id, messages.TYPED_OFFER_OPEN, None)

    parsed = parse_answers.parse_typed_offer(typed_text)
    if parsed.error:
        amount: int | None = None
        includes: str | None = None
    else:
        amount = parsed.amount
        includes = parsed.includes

    counter_state: dict[str, Any] = {
        "offer_id": offer_id,
        "amount": amount,
        "includes": includes,
        "check_message_id": None,
        "offer_message_id": orig_msg_id,
    }
    text_out, markup = _counter_prompt_text(counter_state)
    is_check = amount is not None and isinstance(includes, str) and bool(includes.strip())
    sent_id = send_fn(organizer_id, chat_id, text_out, markup)
    if is_check and sent_id is not None:
        counter_state["check_message_id"] = sent_id

    store.update_conversation(
        organizer_id,
        step="counter",
        data_updates={"counter": counter_state},
        remove_keys=("ask_grab",),
    )
    return True


def handle_counter_text(
    organizer_id: str,
    chat_id: int,
    text: str,
    conversation: dict[str, Any],
    send_fn: SendFn,
) -> None:
    data = conversation.get("data") if isinstance(conversation.get("data"), dict) else {}
    counter = data.get("counter")
    if not isinstance(counter, dict) or not counter.get("offer_id"):
        store.update_conversation(organizer_id, step="menu", remove_keys=("counter",))
        return

    offer_id = counter["offer_id"]
    offer, _ = _offer_owned_by_chat(offer_id, chat_id)
    if not offer or offer.get("status") != "open":
        _handle_closed_or_missing(offer_id, organizer_id, chat_id, None, conversation, send_fn)
        return

    need_amount = counter.get("amount") is None
    need_includes = not (isinstance(counter.get("includes"), str) and counter["includes"].strip())

    if not need_amount and not need_includes:
        repeat_counter_prompt(organizer_id, chat_id, conversation, send_fn)
        return

    parsed = parse_answers.parse_counter(text, need_amount=need_amount, need_includes=need_includes)
    if parsed.error:
        prompt, prompt_markup = _counter_prompt_text(counter)
        send_fn(organizer_id, chat_id, f"{parsed.error}\n\n{prompt}", prompt_markup)
        return

    updated_counter = dict(counter)
    if parsed.amount is not None:
        updated_counter["amount"] = int(parsed.amount)
    if parsed.includes:
        updated_counter["includes"] = parsed.includes

    old_check_id = updated_counter.get("check_message_id")
    text_out, markup = _counter_prompt_text(updated_counter)
    is_check = (
        updated_counter.get("amount") is not None
        and isinstance(updated_counter.get("includes"), str)
        and bool(updated_counter["includes"].strip())
    )
    if is_check and isinstance(old_check_id, int):
        _safe_remove_buttons(chat_id, old_check_id)
        updated_counter["check_message_id"] = None

    sent_id = send_fn(organizer_id, chat_id, text_out, markup)
    if is_check and sent_id is not None:
        updated_counter["check_message_id"] = sent_id

    store.update_conversation(organizer_id, step="counter", data_updates={"counter": updated_counter})


def handle_counter_edit(
    offer_id: str,
    organizer_id: str,
    chat_id: int,
    message_id: int | None,
    conversation: dict[str, Any],
    send_fn: SendFn,
) -> None:
    offer, _ = _offer_owned_by_chat(offer_id, chat_id)
    if not offer or offer.get("status") != "open":
        _handle_closed_or_missing(offer_id, organizer_id, chat_id, message_id, conversation, send_fn)
        return

    data = conversation.get("data") if isinstance(conversation.get("data"), dict) else {}
    counter = data.get("counter") if isinstance(data.get("counter"), dict) else {}
    newest_check_id = counter.get("check_message_id")
    if isinstance(newest_check_id, int) and message_id != newest_check_id:
        _safe_remove_buttons(chat_id, message_id)
        return

    _safe_remove_buttons(chat_id, message_id)
    orig_msg_id = counter.get("offer_message_id") or store.get_offer_bot_tg_message_id(offer_id)
    new_counter = {
        "offer_id": offer_id,
        "amount": None,
        "includes": None,
        "check_message_id": None,
        "offer_message_id": orig_msg_id,
    }
    store.update_conversation(organizer_id, step="counter", data_updates={"counter": new_counter})
    send_fn(organizer_id, chat_id, messages.COUNTER_ASK, buttons.keep_offer_keyboard(offer_id))


def handle_counter_confirm(
    offer_id: str,
    organizer_id: str,
    chat_id: int,
    message_id: int | None,
    conversation: dict[str, Any],
    send_fn: SendFn,
) -> None:
    data = conversation.get("data") if isinstance(conversation.get("data"), dict) else {}
    counter = data.get("counter")
    has_notes = (
        isinstance(counter, dict)
        and counter.get("offer_id") == offer_id
        and counter.get("amount") is not None
        and isinstance(counter.get("includes"), str)
        and bool(counter["includes"].strip())
    )

    if not has_notes:
        offer, _ = _offer_owned_by_chat(offer_id, chat_id)
        if not offer or offer.get("status") != "open":
            _handle_closed_or_missing(offer_id, organizer_id, chat_id, message_id, conversation, send_fn)
            return
        _safe_remove_buttons(chat_id, message_id)
        new_counter = {
            "offer_id": offer_id,
            "amount": None,
            "includes": None,
            "check_message_id": None,
            "offer_message_id": store.get_offer_bot_tg_message_id(offer_id),
        }
        store.update_conversation(organizer_id, step="counter", data_updates={"counter": new_counter})
        send_fn(organizer_id, chat_id, messages.COUNTER_ASK, buttons.keep_offer_keyboard(offer_id))
        return

    newest_check_id = counter.get("check_message_id")
    if isinstance(newest_check_id, int) and message_id != newest_check_id:
        _safe_remove_buttons(chat_id, message_id)
        return

    try:
        supabase.counter_offer(offer_id, chat_id, int(counter["amount"]), counter["includes"].strip())
    except supabase.RuleError as err:
        if str(err) in ("offer_closed", "already_changed", "not_found"):
            _handle_closed_or_missing(offer_id, organizer_id, chat_id, message_id, conversation, send_fn)
            return
        raise

    offer = store.get_offer_by_id(offer_id)
    remove_all_offer_buttons(
        chat_id,
        offer["request_id"] if offer else None,
        offer_id=offer_id,
        extra_ids=(message_id, counter.get("offer_message_id")),
    )
    store.update_conversation(organizer_id, step="menu", remove_keys=("counter",))
    if store.get_open_draft(organizer_id):
        send_fn(organizer_id, chat_id, messages.COUNTER_SENT, None)
        _show_open_draft_menu_if_any(organizer_id, chat_id, send_fn)
    else:
        send_fn(organizer_id, chat_id, messages.COUNTER_SENT, buttons.back_to_menu_keyboard())


def handle_still_interested(
    request_id: str,
    organizer_id: str,
    chat_id: int,
    message_id: int | None,
    send_fn: SendFn,
    show_my_proposals_fn: Callable[[str, int], None],
) -> None:
    """Handle tapping 'I’m still interested' after an offer ended."""
    try:
        supabase.still_interested(request_id, chat_id)
    except supabase.RuleError as err:
        if str(err) in ("already_changed", "not_found"):
            _safe_remove_buttons(chat_id, message_id)
            request = store.get_request_by_id(request_id)
            if (
                request is not None
                and request.get("organizer_id") == organizer_id
                and request.get("status") == "in_discussion"
            ):
                # Second tap after already moved to in_discussion: silent cleanup only.
                return
            show_my_proposals_fn(organizer_id, chat_id)
            return
        raise
    except Exception:
        # Unexpected error: keep the button so the organizer can try again.
        logger.warning("Unexpected error in still_interested")
        return

    _safe_remove_buttons(chat_id, message_id)
    send_fn(organizer_id, chat_id, messages.TEAM_WILL_REPLY, buttons.back_to_menu_keyboard())
