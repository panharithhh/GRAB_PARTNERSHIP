"""Decides what the bot does with each update. Owner: FS3. Steps are in docs/PRD.md.

Never log organizer names, phone numbers or message text.
"""
from typing import Any

from app.bot import buttons, messages, parse_answers, store
from app.services import telegram
from app.services.telegram import TelegramError

CONTACT_FIELDS = ("contact_name", "org_name", "phone")
FIELD_PROMPTS = {
    "contact_name": messages.ASK_NAME,
    "org_name": messages.ASK_ORGANIZATION,
    "phone": messages.ASK_PHONE,
}


def _missing_contact_fields(organizer: dict[str, Any]) -> list[str]:
    return [field for field in CONTACT_FIELDS if not (organizer.get(field) or "").strip()]


def _format_still_missing(missing: list[str], phone_error: str | None) -> str:
    if phone_error == "short":
        lead = messages.PHONE_TOO_SHORT
    elif phone_error in ("long", "invalid"):
        lead = messages.PHONE_NOT_VALID
    else:
        lead = messages.THANK_YOU
    lines = [f"{index}. {FIELD_PROMPTS[field]}" for index, field in enumerate(missing, start=1)]
    return f"{lead}\n\n{messages.STILL_MISSING}\n" + "\n".join(lines)


def _send_reply(
    organizer_id: str,
    chat_id: int,
    text: str,
    reply_markup: list[list[dict[str, str]]] | None = None,
) -> None:
    saved = store.save_message(
        organizer_id=organizer_id,
        sender="bot",
        kind="message",
        body=text,
        delivery="waiting",
    )
    try:
        if reply_markup is not None:
            tg_message_id = telegram.send_buttons(chat_id, text, reply_markup)
        else:
            tg_message_id = telegram.send_message(chat_id, text)
    except TelegramError:
        store.mark_message_delivery(saved["id"], "failed")
        return
    store.mark_message_delivery(saved["id"], "sent", tg_message_id=tg_message_id)


def _send_menu(organizer_id: str, chat_id: int, text: str) -> None:
    store.set_step(organizer_id, "menu")
    has_proposals = store.has_proposals(organizer_id)
    _send_reply(organizer_id, chat_id, text, buttons.menu_keyboard(has_proposals))


def _send_pdf_prompt(organizer_id: str, chat_id: int) -> None:
    store.set_step(organizer_id, "send_pdf")
    limit = store.max_proposals_per_day()
    _send_reply(
        organizer_id,
        chat_id,
        messages.SEND_PDF.format(max=limit),
        buttons.back_to_menu_keyboard(),
    )


def _command_from(text: str) -> str | None:
    stripped = text.strip()
    if not stripped.startswith("/"):
        return None
    token = stripped.split(maxsplit=1)[0].lower()
    return token.split("@", 1)[0]


def _handle_my_proposals(organizer_id: str, chat_id: int) -> None:
    # TODO FS3: connect My proposals list (next task).
    _send_menu(organizer_id, chat_id, messages.MENU)


def _handle_ask_question(organizer_id: str, chat_id: int) -> None:
    # TODO FS3: connect Ask a question flow (next task).
    _send_menu(organizer_id, chat_id, messages.MENU)


def _handle_message(message: dict[str, Any]) -> None:
    chat = message.get("chat") or {}
    if chat.get("type") != "private":
        return
    chat_id = chat.get("id")
    if not isinstance(chat_id, int):
        return

    organizer = store.get_or_create_organizer(chat_id)
    organizer_id = organizer["id"]
    conversation = store.get_or_create_conversation(organizer_id)
    step = conversation.get("step") or "menu"

    if message.get("voice"):
        store.save_message(
            organizer_id=organizer_id,
            sender="organizer",
            kind="message",
            body="[voice]",
            tg_message_id=message.get("message_id"),
        )
        _send_reply(organizer_id, chat_id, messages.NO_VOICE)
        return

    text = message.get("text")
    if not isinstance(text, str):
        store.save_message(
            organizer_id=organizer_id,
            sender="organizer",
            kind="message",
            body="[file]",
            tg_message_id=message.get("message_id"),
        )
        _send_menu(organizer_id, chat_id, messages.MENU)
        return

    store.save_message(
        organizer_id=organizer_id,
        sender="organizer",
        kind="message",
        body=text,
        tg_message_id=message.get("message_id"),
    )

    command = _command_from(text)
    if command == "/start":
        _send_menu(organizer_id, chat_id, messages.START)
        return
    if command == "/menu":
        _send_menu(organizer_id, chat_id, messages.MENU)
        return

    if parse_answers.has_khmer(text):
        _send_reply(organizer_id, chat_id, messages.ENGLISH_ONLY)
        return

    if parse_answers.is_greeting(text):
        _send_menu(organizer_id, chat_id, messages.HELLO)
        return

    if step == "contact":
        missing = _missing_contact_fields(organizer)
        parsed = parse_answers.parse_contact(text, missing)
        if parsed.updates:
            organizer = {**organizer, **store.update_organizer_contact(organizer_id, parsed.updates)}
        still_missing = _missing_contact_fields(organizer)
        if still_missing:
            _send_reply(
                organizer_id,
                chat_id,
                _format_still_missing(still_missing, parsed.phone_error),
                buttons.back_to_menu_keyboard(),
            )
            return
        _send_pdf_prompt(organizer_id, chat_id)
        return

    # Unexpected text outside the contact step returns the menu so the bot is never silent.
    _send_menu(organizer_id, chat_id, messages.MENU)


def _handle_callback(callback: dict[str, Any]) -> None:
    msg = callback.get("message") or {}
    chat = msg.get("chat") or {}
    if chat.get("type") != "private":
        return
    chat_id = chat.get("id")
    if not isinstance(chat_id, int):
        return

    callback_id = callback.get("id")
    if isinstance(callback_id, str) and callback_id:
        try:
            telegram.answer_callback(callback_id)
        except TelegramError:
            pass

    message_id = msg.get("message_id")
    if isinstance(message_id, int):
        try:
            telegram.remove_buttons(chat_id, message_id)
        except TelegramError:
            pass

    organizer = store.get_or_create_organizer(chat_id)
    organizer_id = organizer["id"]
    store.get_or_create_conversation(organizer_id)

    data = callback.get("data")
    if not isinstance(data, str):
        return

    store.save_message(
        organizer_id=organizer_id,
        sender="organizer",
        kind="button",
        body=data,
        tg_message_id=message_id if isinstance(message_id, int) else None,
    )

    if data == buttons.MENU_HOME:
        _send_menu(organizer_id, chat_id, messages.MENU)
        return

    if data == buttons.MENU_SEND:
        if _missing_contact_fields(organizer):
            store.set_step(organizer_id, "contact")
            _send_reply(
                organizer_id,
                chat_id,
                messages.CONTACT,
                buttons.back_to_menu_keyboard(),
            )
        else:
            _send_pdf_prompt(organizer_id, chat_id)
        return

    if data == buttons.MENU_MINE:
        _handle_my_proposals(organizer_id, chat_id)
        return

    if data == buttons.MENU_ASK:
        _handle_ask_question(organizer_id, chat_id)
        return

    _send_menu(organizer_id, chat_id, messages.MENU)


def handle(update: dict) -> None:
    """Handle one Telegram update safely."""
    if not isinstance(update, dict):
        return
    if isinstance(update.get("message"), dict):
        _handle_message(update["message"])
    elif isinstance(update.get("callback_query"), dict):
        _handle_callback(update["callback_query"])
