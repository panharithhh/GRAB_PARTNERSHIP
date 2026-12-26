"""Telegram flow for answering a staff question (Ask for info). Owner: FS3.

Never log organizer names, phone numbers or message text.
"""
from typing import Any, Callable

from app.bot import buttons, messages, parse_answers, store
from app.services import supabase, telegram
from app.services.telegram import TelegramError

SendFn = Callable[[str, int, str, list[list[dict[str, str]]] | None], int | None]

_CLOSED_REQUEST_STATUSES = {"approved", "declined", "closed"}


def _safe_remove_buttons(chat_id: int, message_id: int | None) -> None:
    if isinstance(message_id, int):
        try:
            telegram.remove_buttons(chat_id, message_id)
        except TelegramError:
            pass


def _info_owned_by_chat(info_id: int, chat_id: int) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    info = store.get_info_request_by_id(info_id)
    if not info:
        return None, None
    request = store.get_request_by_id(info["request_id"])
    if not request:
        return None, None
    organizer = store.get_organizer_by_id(request["organizer_id"])
    if not organizer or organizer.get("tg_chat_id") != chat_id:
        return None, None
    return info, request


def clear_answer_state(organizer_id: str, conversation: dict[str, Any]) -> None:
    """Stop the active answer step while leaving the question and its button open."""
    data = conversation.get("data") if isinstance(conversation.get("data"), dict) else {}
    if "answer" in data or conversation.get("step") == "answer":
        step = "menu" if conversation.get("step") == "answer" else None
        store.update_conversation(organizer_id, step=step, remove_keys=("answer",))


def _clear_answer_if_matches(organizer_id: str, conversation: dict[str, Any], info_id: int) -> None:
    data = conversation.get("data") if isinstance(conversation.get("data"), dict) else {}
    answer = data.get("answer")
    if isinstance(answer, dict) and answer.get("info_id") == info_id:
        step = "menu" if conversation.get("step") == "answer" else None
        store.update_conversation(organizer_id, step=step, remove_keys=("answer",))


def _show_open_draft_menu_if_any(organizer_id: str, chat_id: int, send_fn: SendFn) -> None:
    if store.get_open_draft(organizer_id):
        has_proposals = store.has_proposals(organizer_id)
        send_fn(
            organizer_id,
            chat_id,
            messages.MENU,
            buttons.menu_keyboard(has_proposals, has_open_draft=True),
        )


def _remove_all_info_buttons(
    chat_id: int,
    request_id: str | None,
    *,
    question: str | None = None,
    extra_id: int | None = None,
) -> None:
    seen: set[int] = set()
    candidates: list[int | None] = [extra_id]
    if request_id is not None:
        candidates.extend(store.list_info_bot_tg_message_ids(request_id, question=question))
    for msg_id in candidates:
        if isinstance(msg_id, int) and msg_id not in seen:
            seen.add(msg_id)
            _safe_remove_buttons(chat_id, msg_id)


def _handle_already_changed_or_missing(
    info_id: int,
    organizer_id: str,
    chat_id: int,
    message_id: int | None,
    conversation: dict[str, Any],
    send_fn: SendFn,
) -> None:
    info, request = _info_owned_by_chat(info_id, chat_id)
    _clear_answer_if_matches(organizer_id, conversation, info_id)
    if info is not None and request is not None:
        if info.get("answered_at") is not None:
            _remove_all_info_buttons(chat_id, request["id"], question=info.get("question"), extra_id=message_id)
            # Already answered: only remove the button.
            return
        if request.get("status") in _CLOSED_REQUEST_STATUSES:
            _remove_all_info_buttons(chat_id, request["id"], extra_id=message_id)
            send_fn(organizer_id, chat_id, messages.ANSWER_NOT_NEEDED, buttons.back_to_menu_keyboard())
            return
    _safe_remove_buttons(chat_id, message_id)
    send_fn(organizer_id, chat_id, messages.ANSWER_NOT_NEEDED, buttons.back_to_menu_keyboard())


def handle_answer_button(
    info_id: int,
    organizer_id: str,
    chat_id: int,
    message_id: int | None,
    conversation: dict[str, Any],
    send_fn: SendFn,
) -> None:
    """Start answering a staff question when the organizer taps '✍️ Answer'."""
    info, request = _info_owned_by_chat(info_id, chat_id)
    if not info or not request:
        _safe_remove_buttons(chat_id, message_id)
        send_fn(organizer_id, chat_id, messages.ANSWER_NOT_NEEDED, buttons.back_to_menu_keyboard())
        return
    if info.get("answered_at") is not None:
        _safe_remove_buttons(chat_id, message_id)
        _clear_answer_if_matches(organizer_id, conversation, info_id)
        return
    if request.get("status") in _CLOSED_REQUEST_STATUSES:
        _safe_remove_buttons(chat_id, message_id)
        _clear_answer_if_matches(organizer_id, conversation, info_id)
        send_fn(organizer_id, chat_id, messages.ANSWER_NOT_NEEDED, buttons.back_to_menu_keyboard())
        return

    # Keep the button on the question until the answer is actually saved.
    answer_state = {"info_id": info_id, "question_message_id": message_id}
    store.update_conversation(
        organizer_id,
        step="answer",
        data_updates={"answer": answer_state},
        remove_keys=("counter",),
    )
    send_fn(organizer_id, chat_id, messages.ANSWER_ASK, buttons.back_to_menu_keyboard())


def handle_answer_text(
    organizer_id: str,
    chat_id: int,
    text: str,
    conversation: dict[str, Any],
    send_fn: SendFn,
) -> None:
    """Submit the organizer's exact text to supabase.answer_info (including trailing '?')."""
    data = conversation.get("data") if isinstance(conversation.get("data"), dict) else {}
    answer = data.get("answer")
    if not isinstance(answer, dict) or not isinstance(answer.get("info_id"), int):
        store.update_conversation(organizer_id, step="menu", remove_keys=("answer",))
        return

    info_id = answer["info_id"]
    question_msg_id = answer.get("question_message_id")

    if not parse_answers.has_meaningful_text(text):
        send_fn(
            organizer_id,
            chat_id,
            f"{messages.SHORT_ANSWER}\n\n{messages.ANSWER_ASK}",
            buttons.back_to_menu_keyboard(),
        )
        return

    # On unexpected errors, let it propagate so step, data and the button remain for retry.
    try:
        supabase.answer_info(info_id, chat_id, text)
    except supabase.RuleError as err:
        if str(err) in ("already_changed", "not_found"):
            _handle_already_changed_or_missing(
                info_id, organizer_id, chat_id, question_msg_id, conversation, send_fn
            )
            return
        raise

    # Clear state and remove buttons (including any reminder message) only after answer_info succeeds.
    info = store.get_info_request_by_id(info_id)
    _remove_all_info_buttons(
        chat_id,
        info["request_id"] if info else None,
        question=info.get("question") if info else None,
        extra_id=question_msg_id,
    )
    store.update_conversation(organizer_id, step="menu", remove_keys=("answer",))
    if store.get_open_draft(organizer_id):
        send_fn(organizer_id, chat_id, messages.ANSWER_RECEIVED, None)
        _show_open_draft_menu_if_any(organizer_id, chat_id, send_fn)
    else:
        send_fn(organizer_id, chat_id, messages.ANSWER_RECEIVED, buttons.back_to_menu_keyboard())
