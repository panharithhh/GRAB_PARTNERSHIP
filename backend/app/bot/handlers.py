"""Decides what the bot does with each update. Owner: FS3. Steps are in docs/PRD.md.

Never log organizer names, phone numbers, file names or message text.
"""
from datetime import datetime, timezone
import hashlib
import logging
from typing import Any
from uuid import uuid4

from app.bot import after_read, answer_flow, buttons, draft_flow, faq_flow, group_alert, messages, offer_flow, parse_answers, queue_flow, store
from app.services import limits, storage, telegram
from app.services.storage import StorageError
from app.services.telegram import FileTooLargeError, TelegramError

logger = logging.getLogger(__name__)

CONTACT_FIELDS = ("contact_name", "org_name", "phone")
FIELD_PROMPTS = {
    "contact_name": messages.ASK_NAME,
    "org_name": messages.ASK_ORGANIZATION,
    "phone": messages.ASK_PHONE,
}
_NON_DOC_MEDIA_KEYS = ("photo", "video", "audio", "animation", "sticker", "video_note")


def _missing_contact_fields(organizer: dict[str, Any]) -> list[str]:
    return [field for field in CONTACT_FIELDS if not (organizer.get(field) or "").strip()]


def _is_quiet_now(conversation: dict[str, Any]) -> bool:
    raw = conversation.get("quiet_until")
    if not raw:
        return False
    try:
        until = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    except ValueError:
        return False
    if until.tzinfo is None:
        until = until.replace(tzinfo=timezone.utc)
    return until > datetime.now(timezone.utc)


def _reading_file_id(conversation: dict[str, Any]) -> str | None:
    data = conversation.get("data")
    if not isinstance(data, dict):
        return None
    value = data.get("reading_file_id")
    return value if isinstance(value, str) and value else None


def _format_still_missing(
    missing: list[str],
    phone_error: str | None,
    text_error: str | None = None,
) -> str:
    leads: list[str] = []
    if text_error:
        leads.append(text_error)
    if phone_error == "short":
        leads.append(messages.PHONE_TOO_SHORT)
    elif phone_error in ("long", "invalid"):
        leads.append(messages.PHONE_NOT_VALID)
    lead = "\n".join(leads) if leads else messages.THANK_YOU
    lines = [f"{index}. {FIELD_PROMPTS[field]}" for index, field in enumerate(missing, start=1)]
    return f"{lead}\n\n{messages.STILL_MISSING}\n" + "\n".join(lines)


def _send_reply_id(
    organizer_id: str,
    chat_id: int,
    text: str,
    reply_markup: list[list[dict[str, str]]] | None = None,
    *,
    request_id: str | None = None,
    offer_id: str | None = None,
    keep_waiting_on_error: bool = False,
) -> int | None:
    saved = store.save_message(
        organizer_id=organizer_id,
        sender="bot",
        kind="message",
        body=text,
        delivery="waiting",
        request_id=request_id,
        offer_id=offer_id,
    )
    try:
        if reply_markup is not None:
            tg_message_id = telegram.send_buttons(chat_id, text, reply_markup)
        else:
            tg_message_id = telegram.send_message(chat_id, text)
    except TelegramError as error:
        if keep_waiting_on_error and error.error_code != 403:
            # Leave delivery="waiting" so the send_message job retries later without raising.
            return None
        store.mark_message_delivery(saved["id"], "failed")
        return None
    store.mark_message_delivery(saved["id"], "sent", tg_message_id=tg_message_id)
    return tg_message_id


def _send_reply(
    organizer_id: str,
    chat_id: int,
    text: str,
    reply_markup: list[list[dict[str, str]]] | None = None,
    *,
    request_id: str | None = None,
    offer_id: str | None = None,
    keep_waiting_on_error: bool = False,
) -> bool:
    return (
        _send_reply_id(
            organizer_id,
            chat_id,
            text,
            reply_markup,
            request_id=request_id,
            offer_id=offer_id,
            keep_waiting_on_error=keep_waiting_on_error,
        )
        is not None
    )


def _send_menu(
    organizer_id: str,
    chat_id: int,
    text: str,
    *,
    has_open_draft: bool | None = None,
) -> None:
    store.set_step(organizer_id, "menu")
    has_proposals = store.has_proposals(organizer_id)
    open_draft = store.get_open_draft(organizer_id) if has_open_draft is None else has_open_draft
    next_file = None
    queued_count = 0
    if not open_draft:
        next_prompt = queue_flow.next_queue_prompt(organizer_id)
        if next_prompt is not None:
            next_file, queued_count = next_prompt
    _send_reply(
        organizer_id,
        chat_id,
        text,
        buttons.menu_keyboard(
            has_proposals,
            has_open_draft=bool(open_draft),
            next_file=next_file,
            queued_count=queued_count,
        ),
    )


def _leave_current_step_to_menu(
    organizer_id: str,
    chat_id: int,
    conversation: dict[str, Any],
) -> bool:
    """Clear active step state and old prompt buttons, keeping draft/offer/question open."""
    queue_flow.clear_another_buttons(chat_id, conversation)
    open_draft = store.get_open_draft(organizer_id)
    remove_keys = (
        "summary_message_id",
        "counter",
        "answer",
        "ask_grab",
        "pending_pdf",
        "another_message_id",
        "contact_sent_group",
    ) if open_draft else (
        "counter",
        "answer",
        "ask_grab",
        "pending_pdf",
        "another_message_id",
        "contact_sent_group",
    )
    if open_draft:
        draft_flow.clear_old_summary_buttons(chat_id, conversation)
    store.update_conversation(organizer_id, step="menu", remove_keys=remove_keys)
    return bool(open_draft)


def _open_menu_saving_draft(
    organizer_id: str,
    chat_id: int,
    conversation: dict[str, Any],
    *,
    greeting_text: str | None = None,
) -> None:
    has_open_draft = _leave_current_step_to_menu(organizer_id, chat_id, conversation)
    if has_open_draft:
        _send_menu(organizer_id, chat_id, greeting_text or messages.SAVED, has_open_draft=True)
        return
    _send_menu(organizer_id, chat_id, greeting_text or messages.MENU, has_open_draft=False)


def _send_pdf_prompt(organizer_id: str, chat_id: int) -> None:
    store.set_step(organizer_id, "send_pdf")
    limit = store.max_proposals_per_day()
    _send_reply(
        organizer_id,
        chat_id,
        messages.SEND_PDF.format(max=limit),
        buttons.back_to_menu_keyboard(),
    )


def _repeat_contact_prompt(organizer: dict[str, Any], organizer_id: str, chat_id: int) -> None:
    missing = _missing_contact_fields(organizer)
    if len(missing) == len(CONTACT_FIELDS):
        _send_reply(organizer_id, chat_id, messages.CONTACT, buttons.back_to_menu_keyboard())
    else:
        _send_reply(
            organizer_id,
            chat_id,
            _format_still_missing(missing, None),
            buttons.back_to_menu_keyboard(),
        )


def _repeat_or_back(
    organizer: dict[str, Any],
    conversation: dict[str, Any],
    chat_id: int,
    notice: str,
) -> None:
    """Send notice with no buttons if a prompt repeats right after; otherwise add Back to menu."""
    organizer_id = organizer["id"]
    step = conversation.get("step") or "menu"

    if step == "answer":
        _send_reply(organizer_id, chat_id, notice)
        _send_reply(organizer_id, chat_id, messages.ANSWER_ASK, buttons.back_to_menu_keyboard())
        return

    if step == "counter":
        _send_reply(organizer_id, chat_id, notice)
        offer_flow.repeat_counter_prompt(organizer_id, chat_id, conversation, _send_reply_id)
        return

    if step == "contact":
        _send_reply(organizer_id, chat_id, notice)
        _repeat_contact_prompt(organizer, organizer_id, chat_id)
        return

    if step == "ask_team":
        _send_reply(organizer_id, chat_id, notice)
        _send_reply(organizer_id, chat_id, messages.ASK_TEAM, buttons.back_to_menu_keyboard())
        return

    if step == "ask_pick":
        open_reqs = store.list_open_or_approved_requests(organizer_id)
        if len(open_reqs) >= 2:
            _send_reply(organizer_id, chat_id, notice)
            _send_reply(organizer_id, chat_id, messages.WHICH_EVENT, buttons.which_event_keyboard(open_reqs))
            return
        _send_reply(organizer_id, chat_id, notice)
        _send_reply(organizer_id, chat_id, messages.ASK_TEAM, buttons.back_to_menu_keyboard())
        return

    if step in draft_flow.DRAFT_STEPS:
        open_draft = store.get_open_draft(organizer_id)
        if open_draft:
            _send_reply(organizer_id, chat_id, notice)
            draft_flow.repeat_current_step(organizer_id, chat_id, open_draft, conversation, _send_reply_id)
            return

    _send_reply(organizer_id, chat_id, notice, buttons.back_to_menu_keyboard())


def _non_text_placeholder(message: dict[str, Any]) -> str:
    if message.get("location"):
        return "[location]"
    if message.get("contact"):
        return "[contact]"
    if message.get("poll"):
        return "[poll]"
    return "[file]"


def _repeat_typing_step(
    organizer: dict[str, Any],
    conversation: dict[str, Any],
    chat_id: int,
) -> None:
    organizer_id = organizer["id"]
    step = conversation.get("step") or "menu"
    if step == "contact":
        _repeat_contact_prompt(organizer, organizer_id, chat_id)
    elif step == "counter":
        offer_flow.repeat_counter_prompt(organizer_id, chat_id, conversation, _send_reply_id)
    elif step == "ask_team":
        _send_reply(organizer_id, chat_id, messages.ASK_TEAM, buttons.back_to_menu_keyboard())
    elif step in ("draft_missing", "draft_edit"):
        open_draft = store.get_open_draft(organizer_id)
        if open_draft:
            draft_flow.repeat_current_step(organizer_id, chat_id, open_draft, conversation, _send_reply_id)
        else:
            _open_menu_saving_draft(organizer_id, chat_id, conversation, greeting_text=messages.HELLO)


def _handle_upload_prompt(
    organizer: dict[str, Any],
    conversation: dict[str, Any],
    chat_id: int,
) -> None:
    organizer_id = organizer["id"]
    if conversation.get("step") == "counter":
        offer_flow.repeat_counter_prompt(organizer_id, chat_id, conversation, _send_reply_id)
        return

    reading_id = _reading_file_id(conversation)
    if reading_id:
        if after_read.recover_stuck_reading(organizer_id, reading_id):
            return
        _send_reply(organizer_id, chat_id, messages.STILL_READING, buttons.back_to_menu_keyboard())
        return
    open_draft = store.get_open_draft(organizer_id)
    if open_draft:
        draft_flow.repeat_current_step(organizer_id, chat_id, open_draft, conversation, _send_reply_id)
        return
    if _missing_contact_fields(organizer):
        store.set_step(organizer_id, "contact")
        _send_reply(
            organizer_id,
            chat_id,
            messages.CONTACT,
            buttons.back_to_menu_keyboard(),
        )
        return
    _send_pdf_prompt(organizer_id, chat_id)


def _command_from(text: str) -> str | None:
    stripped = text.strip()
    if not stripped.startswith("/"):
        return None
    token = stripped.split(maxsplit=1)[0].lower()
    return token.split("@", 1)[0]


def _handle_my_proposals(organizer_id: str, chat_id: int) -> None:
    faq_flow.show_my_proposals(organizer_id, chat_id, _send_reply_id)


def _handle_ask_question(organizer_id: str, chat_id: int) -> None:
    faq_flow.show_faq_menu(organizer_id, chat_id, _send_reply_id)


def _is_file_message(message: dict[str, Any]) -> bool:
    return isinstance(message.get("document"), dict) or any(message.get(k) for k in _NON_DOC_MEDIA_KEYS)


def _validate_doc_and_limits(
    organizer_id: str,
    chat_id: int,
    doc: Any,
    oversize: bool,
    *,
    send_back_button: bool = True,
) -> tuple[str, str, int | None] | None:
    """Validate document type, size and daily limits. Returns (tg_file_id, file_name, file_size) or None."""
    markup = buttons.back_to_menu_keyboard() if send_back_button else None
    if not isinstance(doc, dict):
        _send_reply(organizer_id, chat_id, messages.NOT_PDF, markup)
        return None

    mime_type = doc.get("mime_type")
    mime_lower = mime_type.strip().lower() if isinstance(mime_type, str) else ""
    file_name = queue_flow.clean_file_name(doc.get("file_name"))
    if mime_lower != "application/pdf" and not file_name.lower().endswith(".pdf"):
        _send_reply(organizer_id, chat_id, messages.NOT_PDF, markup)
        return None

    if oversize:
        _send_reply(organizer_id, chat_id, messages.TOO_BIG, markup)
        return None

    limit_result = limits.check_upload_limit(organizer_id)
    if not limit_result.allowed:
        if limit_result.reason == "wrong_files":
            _send_reply(organizer_id, chat_id, messages.WRONG_FILES_STOP, markup)
        else:
            _send_reply(
                organizer_id,
                chat_id,
                messages.DAILY_LIMIT.format(max=limit_result.max_proposals_per_day),
                markup,
            )
        return None

    tg_file_id = doc.get("file_id")
    if not isinstance(tg_file_id, str) or not tg_file_id:
        _send_reply(organizer_id, chat_id, messages.CANT_READ, markup)
        return None

    file_size = doc.get("file_size")
    size_int = file_size if isinstance(file_size, int) and not isinstance(file_size, bool) else None
    return tg_file_id, file_name, size_int


def _download_and_verify_pdf(
    organizer_id: str,
    chat_id: int,
    tg_file_id: str,
    *,
    send_back_button: bool = True,
) -> bytes | None:
    """Download a Telegram file and verify it starts with %PDF-."""
    markup = buttons.back_to_menu_keyboard() if send_back_button else None
    try:
        data = telegram.download_file(tg_file_id)
    except FileTooLargeError:
        _send_reply(organizer_id, chat_id, messages.TOO_BIG, markup)
        return None
    except TelegramError:
        _send_reply(organizer_id, chat_id, messages.CANT_READ, markup)
        return None

    if not data or not data.startswith(b"%PDF-"):
        _send_reply(organizer_id, chat_id, messages.NOT_PDF, markup)
        return None
    return data


def _handle_file(
    message: dict[str, Any],
    organizer: dict[str, Any],
    conversation: dict[str, Any],
    chat_id: int,
) -> None:
    organizer_id = organizer["id"]
    store.save_message(
        organizer_id=organizer_id,
        sender="organizer",
        kind="message",
        body="[file]",
        tg_message_id=message.get("message_id"),
    )

    step = conversation.get("step") or "menu"
    doc = message.get("document")
    file_size = doc.get("file_size") if isinstance(doc, dict) else None
    oversize = (
        isinstance(file_size, int)
        and not isinstance(file_size, bool)
        and file_size > telegram.MAX_FILE_BYTES
    )
    raw_group = message.get("media_group_id")
    media_group_id = raw_group if isinstance(raw_group, str) and raw_group else None

    if step == "answer":
        _repeat_or_back(organizer, conversation, chat_id, messages.TOO_BIG if oversize else messages.NOT_PDF)
        return

    if step == "counter":
        _repeat_or_back(organizer, conversation, chat_id, messages.TOO_BIG if oversize else messages.NOT_PDF)
        return

    if step == "contact":
        if media_group_id and not store.try_mark_contact_group_sent(organizer_id, media_group_id):
            return
        _repeat_or_back(organizer, conversation, chat_id, messages.TOO_BIG if oversize else messages.NOT_PDF)
        return

    if _missing_contact_fields(organizer):
        if media_group_id:
            if not store.try_mark_contact_group_sent(organizer_id, media_group_id):
                return
        else:
            store.set_step(organizer_id, "contact")
        _send_reply(
            organizer_id,
            chat_id,
            messages.CONTACT,
            buttons.back_to_menu_keyboard(),
        )
        return

    reading_id = _reading_file_id(conversation)
    if reading_id:
        if after_read.recover_stuck_reading(organizer_id, reading_id):
            return
        conv_data = conversation.get("data") if isinstance(conversation.get("data"), dict) else {}
        if media_group_id and conv_data.get("reading_media_group_id") == media_group_id:
            checked = _validate_doc_and_limits(organizer_id, chat_id, doc, oversize)
            if checked is None:
                return
            tg_file_id, file_name, _ = checked
            data = _download_and_verify_pdf(organizer_id, chat_id, tg_file_id)
            if data is None:
                return
            if queue_flow.enqueue_downloaded_pdf(organizer_id, chat_id, file_name, data, _send_reply_id):
                queue_flow.maybe_send_one_by_one(
                    organizer_id, chat_id, media_group_id, _send_reply_id, with_back_button=True
                )
            return
        _send_reply(organizer_id, chat_id, messages.STILL_READING, buttons.back_to_menu_keyboard())
        return

    open_draft = store.get_open_draft(organizer_id)
    if open_draft:
        if media_group_id:
            checked = _validate_doc_and_limits(organizer_id, chat_id, doc, oversize)
            if checked is None:
                return
            tg_file_id, file_name, _ = checked
            data = _download_and_verify_pdf(organizer_id, chat_id, tg_file_id)
            if data is None:
                return
            if queue_flow.enqueue_downloaded_pdf(organizer_id, chat_id, file_name, data, _send_reply_id):
                if queue_flow.maybe_send_one_by_one(
                    organizer_id, chat_id, media_group_id, _send_reply_id, with_back_button=False
                ):
                    draft_flow.repeat_current_step(organizer_id, chat_id, open_draft, conversation, _send_reply_id)
            return

        # Single PDF while a proposal draft is open: validate without downloading and ask.
        checked = _validate_doc_and_limits(organizer_id, chat_id, doc, oversize, send_back_button=False)
        if checked is None:
            draft_flow.repeat_current_step(organizer_id, chat_id, open_draft, conversation, _send_reply_id)
            return
        tg_file_id, file_name, size_int = checked
        queue_flow.clear_another_buttons(chat_id, conversation)
        another_msg_id = _send_reply_id(
            organizer_id,
            chat_id,
            messages.ANOTHER_PROPOSAL,
            buttons.another_proposal_keyboard(),
        )
        pending = {
            "tg_file_id": tg_file_id,
            "file_name": file_name,
            "file_size": size_int,
        }
        updates: dict[str, Any] = {"pending_pdf": pending}
        if another_msg_id is not None:
            updates["another_message_id"] = another_msg_id
        store.update_conversation(organizer_id, data_updates=updates)
        return

    checked = _validate_doc_and_limits(organizer_id, chat_id, doc, oversize)
    if checked is None:
        return
    tg_file_id, file_name, _ = checked

    data = _download_and_verify_pdf(organizer_id, chat_id, tg_file_id)
    if data is None:
        return

    file_id = str(uuid4())
    # Conditional update before saving so two PDFs arriving together never both pass.
    if not store.try_set_reading_state(organizer_id, file_id, media_group_id=media_group_id):
        fresh_conv = store.get_or_create_conversation(organizer_id)
        fresh_data = fresh_conv.get("data") if isinstance(fresh_conv.get("data"), dict) else {}
        if media_group_id and fresh_data.get("reading_media_group_id") == media_group_id:
            if queue_flow.enqueue_downloaded_pdf(organizer_id, chat_id, file_name, data, _send_reply_id):
                queue_flow.maybe_send_one_by_one(
                    organizer_id, chat_id, media_group_id, _send_reply_id, with_back_button=True
                )
        else:
            _send_reply(organizer_id, chat_id, messages.STILL_READING, buttons.back_to_menu_keyboard())
        return

    try:
        r2_key = storage.save_pdf(organizer_id, file_id, data)
    except (StorageError, Exception):
        store.claim_reading_file(organizer_id, file_id)
        _send_reply(organizer_id, chat_id, messages.CANT_READ, buttons.back_to_menu_keyboard())
        return

    try:
        store.create_proposal_file(
            file_id=file_id,
            organizer_id=organizer_id,
            r2_key=r2_key,
            file_name=file_name,
            num_bytes=len(data),
            sha256=hashlib.sha256(data).hexdigest(),
        )
    except Exception:
        store.claim_reading_file(organizer_id, file_id)
        _send_reply(organizer_id, chat_id, messages.CANT_READ, buttons.back_to_menu_keyboard())
        return

    over_limit, max_per_day = limits.proposal_over_daily_limit(organizer_id)
    if over_limit:
        store.mark_proposal_file_failed(file_id)
        store.claim_reading_file(organizer_id, file_id)
        _send_reply(
            organizer_id,
            chat_id,
            messages.FILE_TOMORROW.format(max=max_per_day, file=file_name),
            buttons.back_to_menu_keyboard(),
        )
        return

    try:
        store.queue_read_proposal_job(file_id)
    except Exception:
        store.mark_proposal_file_failed(file_id)
        store.claim_reading_file(organizer_id, file_id)
        _send_reply(organizer_id, chat_id, messages.CANT_READ, buttons.back_to_menu_keyboard())
        return

    # Job is queued; do not undo anything if sending READING fails.
    if not _send_reply(organizer_id, chat_id, messages.READING):
        logger.warning("Failed to send READING message")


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
        _repeat_or_back(organizer, conversation, chat_id, messages.NO_VOICE)
        return

    if _is_file_message(message):
        _handle_file(message, organizer, conversation, chat_id)
        return

    text = message.get("text")
    if not isinstance(text, str):
        store.save_message(
            organizer_id=organizer_id,
            sender="organizer",
            kind="message",
            body=_non_text_placeholder(message),
            tg_message_id=message.get("message_id"),
        )
        reading_id = _reading_file_id(conversation)
        if reading_id and step == "reading":
            if after_read.recover_stuck_reading(organizer_id, reading_id):
                return
            _send_reply(organizer_id, chat_id, messages.STILL_READING, buttons.back_to_menu_keyboard())
            return
        _repeat_or_back(organizer, conversation, chat_id, messages.TEXT_OR_PDF)
        return

    command = _command_from(text)

    # During quiet time at the menu, forward straight to staff without language check or reply.
    if step == "menu" and _is_quiet_now(conversation) and command not in ("/start", "/menu"):
        already_waiting = store.has_waiting_staff_message(organizer_id)
        store.save_message(
            organizer_id=organizer_id,
            sender="organizer",
            kind="message",
            body=text,
            tg_message_id=message.get("message_id"),
            needs_reply=True,
        )
        if not already_waiting:
            try:
                group_alert.send_question_alert(organizer.get("contact_name"), organizer.get("org_name"))
            except Exception:
                logger.warning("Failed to send quiet-time GROUP_QUESTION alert")
        return

    # During answer step, /start, /menu and Khmer are handled before calling answer_info so we
    # never save a duplicate row or send Khmer as an answer.
    if step == "answer" and command not in ("/start", "/menu"):
        if parse_answers.has_khmer(text):
            _repeat_or_back(organizer, conversation, chat_id, messages.ENGLISH_ONLY)
            return
        answer_flow.handle_answer_text(organizer_id, chat_id, text, conversation, _send_reply_id)
        return

    saved_msg = store.save_message(
        organizer_id=organizer_id,
        sender="organizer",
        kind="message",
        body=text,
        tg_message_id=message.get("message_id"),
    )

    if command == "/start":
        _send_menu(organizer_id, chat_id, messages.START)
        return
    if command == "/menu":
        _open_menu_saving_draft(organizer_id, chat_id, conversation)
        return

    if parse_answers.has_khmer(text):
        _repeat_or_back(organizer, conversation, chat_id, messages.ENGLISH_ONLY)
        return

    if _reading_file_id(conversation) and step == "reading":
        _send_reply(organizer_id, chat_id, messages.STILL_READING, buttons.back_to_menu_keyboard())
        return

    if parse_answers.is_greeting(text):
        if step in ("contact", "draft_missing", "draft_edit", "counter", "ask_team"):
            _repeat_typing_step(organizer, conversation, chat_id)
            return
        _open_menu_saving_draft(organizer_id, chat_id, conversation, greeting_text=messages.HELLO)
        return

    if step in ("menu", "send_pdf") and parse_answers.is_menu_word(text):
        _open_menu_saving_draft(organizer_id, chat_id, conversation)
        return

    if step == "menu" and faq_flow.is_ack_only(text):
        _send_menu(organizer_id, chat_id, messages.YOU_WELCOME)
        return

    if step == "ask_team":
        faq_flow.handle_ask_team_text(organizer, chat_id, saved_msg["id"], _send_reply_id)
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
                _format_still_missing(still_missing, parsed.phone_error, parsed.text_error),
                buttons.back_to_menu_keyboard(),
            )
            return
        _send_pdf_prompt(organizer_id, chat_id)
        return

    if step == "counter":
        offer_flow.handle_counter_text(organizer_id, chat_id, text, conversation, _send_reply_id)
        return

    if step in draft_flow.DRAFT_STEPS:
        open_draft = store.get_open_draft(organizer_id)
        if open_draft:
            draft_flow.handle_draft_text(
                organizer_id,
                chat_id,
                text,
                open_draft,
                conversation,
                _send_reply_id,
            )
            return

    # Typed question at the menu goes through FAQ rules / match_question.
    faq_flow.handle_typed_question(
        organizer_id,
        chat_id,
        text,
        saved_msg["id"],
        _send_reply_id,
        organizer=organizer,
        conversation=conversation,
    )


def _is_draft_action_callback(data: str) -> bool:
    return data.startswith(
        (
            buttons.DRAFT_CONFIRM_PREFIX,
            buttons.DRAFT_EDIT_PREFIX,
            buttons.EDIT_FIELD_PREFIX,
            buttons.EDIT_PKG_PREFIX,
            buttons.OFFER_ACCEPT_PREFIX,
            buttons.OFFER_COUNTER_PREFIX,
            buttons.OFFER_DECLINE_PREFIX,
            buttons.OFFER_YES_PREFIX,
            buttons.OFFER_KEEP_PREFIX,
            buttons.COUNTER_CONFIRM_PREFIX,
            buttons.COUNTER_EDIT_PREFIX,
            buttons.INFO_ANSWER_PREFIX,
            buttons.STILL_INTERESTED_PREFIX,
        )
    )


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

    data = callback.get("data")
    message_id = msg.get("message_id")
    msg_id_int = message_id if isinstance(message_id, int) else None

    if not isinstance(data, str):
        if msg_id_int is not None:
            try:
                telegram.remove_buttons(chat_id, msg_id_int)
            except TelegramError:
                pass
        return

    # Confirm/Edit callbacks manage button removal themselves so an unexpected Confirm
    # failure keeps the buttons available for retry.
    if msg_id_int is not None and not _is_draft_action_callback(data):
        try:
            telegram.remove_buttons(chat_id, msg_id_int)
        except TelegramError:
            pass

    organizer = store.get_or_create_organizer(chat_id)
    organizer_id = organizer["id"]
    conversation = store.get_or_create_conversation(organizer_id)

    store.save_message(
        organizer_id=organizer_id,
        sender="organizer",
        kind="button",
        body=data,
        tg_message_id=msg_id_int,
    )

    if data.startswith(buttons.INFO_ANSWER_PREFIX):
        try:
            info_id = int(data[len(buttons.INFO_ANSWER_PREFIX):])
        except ValueError:
            return
        answer_flow.handle_answer_button(
            info_id, organizer_id, chat_id, msg_id_int, conversation, _send_reply_id
        )
        return

    # Tapping any other button stops an active answer step (leaving the question button open).
    if data != buttons.MENU_HOME:
        answer_flow.clear_answer_state(organizer_id, conversation)
        conversation = store.get_or_create_conversation(organizer_id)

    if data == buttons.MENU_HOME:
        _open_menu_saving_draft(organizer_id, chat_id, conversation)
        return

    if data == buttons.DRAFT_CONTINUE:
        open_draft = store.get_open_draft(organizer_id)
        if open_draft:
            draft_flow.show_initial_missing_or_summary(
                organizer_id,
                chat_id,
                open_draft,
                conversation,
                _send_reply_id,
            )
        else:
            _send_menu(organizer_id, chat_id, messages.MENU, has_open_draft=False)
        return

    if data.startswith(buttons.DRAFT_CONFIRM_PREFIX):
        draft_id = data[len(buttons.DRAFT_CONFIRM_PREFIX):]
        draft_flow.handle_confirm_button(
            organizer_id,
            chat_id,
            draft_id,
            msg_id_int,
            conversation,
            _send_reply_id,
        )
        return

    if data.startswith(buttons.DRAFT_EDIT_PREFIX):
        draft_id = data[len(buttons.DRAFT_EDIT_PREFIX):]
        draft_flow.handle_edit_button(
            organizer_id,
            chat_id,
            draft_id,
            msg_id_int,
            conversation,
            _send_reply_id,
        )
        return

    if data.startswith(buttons.EDIT_FIELD_PREFIX):
        field_key = data[len(buttons.EDIT_FIELD_PREFIX):]
        draft_flow.handle_edit_field_choice(
            organizer_id,
            chat_id,
            field_key,
            msg_id_int,
            _send_reply_id,
        )
        return

    if data.startswith(buttons.EDIT_PKG_PREFIX):
        pkg_idx = data[len(buttons.EDIT_PKG_PREFIX):]
        draft_flow.handle_edit_field_choice(
            organizer_id,
            chat_id,
            f"package_price:{pkg_idx}",
            msg_id_int,
            _send_reply_id,
        )
        return

    if data == buttons.DRAFT_EDIT_BACK:
        draft_flow.handle_edit_back(
            organizer_id,
            chat_id,
            msg_id_int,
            conversation,
            _send_reply_id,
        )
        return

    if data in (buttons.QUEUE_NEXT, buttons.QUEUE_REPLACE, buttons.QUEUE_CANCEL):
        queue_flow.handle_another_choice(
            data,
            organizer_id,
            chat_id,
            msg_id_int,
            conversation,
            _send_reply_id,
            draft_flow.repeat_current_step,
            draft_flow.clear_old_summary_buttons,
            _send_menu,
        )
        return

    if data == buttons.QUEUE_START:
        queue_flow.handle_next_button(
            organizer_id,
            chat_id,
            conversation,
            _send_reply_id,
            draft_flow.repeat_current_step,
            _send_menu,
        )
        return

    if data.startswith(buttons.OFFER_ACCEPT_PREFIX):
        offer_id = data[len(buttons.OFFER_ACCEPT_PREFIX):]
        offer_flow.handle_accept(offer_id, organizer_id, chat_id, msg_id_int, conversation, _send_reply_id)
        return

    if data.startswith(buttons.OFFER_DECLINE_PREFIX):
        offer_id = data[len(buttons.OFFER_DECLINE_PREFIX):]
        offer_flow.handle_decline_prompt(offer_id, organizer_id, chat_id, msg_id_int, conversation, _send_reply_id)
        return

    if data.startswith(buttons.OFFER_YES_PREFIX):
        offer_id = data[len(buttons.OFFER_YES_PREFIX):]
        offer_flow.handle_decline_yes(offer_id, organizer_id, chat_id, msg_id_int, conversation, _send_reply_id)
        return

    if data.startswith(buttons.OFFER_KEEP_PREFIX):
        offer_id = data[len(buttons.OFFER_KEEP_PREFIX):]
        offer_flow.handle_keep_offer(offer_id, organizer_id, chat_id, msg_id_int, conversation, _send_reply_id)
        return

    if data.startswith(buttons.OFFER_COUNTER_PREFIX):
        offer_id = data[len(buttons.OFFER_COUNTER_PREFIX):]
        offer_flow.handle_counter_start(offer_id, organizer_id, chat_id, msg_id_int, conversation, _send_reply_id)
        return

    if data.startswith(buttons.COUNTER_CONFIRM_PREFIX):
        offer_id = data[len(buttons.COUNTER_CONFIRM_PREFIX):]
        offer_flow.handle_counter_confirm(offer_id, organizer_id, chat_id, msg_id_int, conversation, _send_reply_id)
        return

    if data.startswith(buttons.COUNTER_EDIT_PREFIX):
        offer_id = data[len(buttons.COUNTER_EDIT_PREFIX):]
        offer_flow.handle_counter_edit(offer_id, organizer_id, chat_id, msg_id_int, conversation, _send_reply_id)
        return

    if data.startswith(buttons.STILL_INTERESTED_PREFIX):
        request_id = data[len(buttons.STILL_INTERESTED_PREFIX):]
        offer_flow.handle_still_interested(
            request_id,
            organizer_id,
            chat_id,
            msg_id_int,
            _send_reply_id,
            _handle_my_proposals,
        )
        return

    if data.startswith(buttons.FAQ_ANSWER_PREFIX):
        try:
            answer_id = int(data[len(buttons.FAQ_ANSWER_PREFIX):])
        except ValueError:
            return
        _leave_current_step_to_menu(organizer_id, chat_id, conversation)
        faq_flow.handle_faq_button(answer_id, organizer_id, chat_id, _send_reply_id)
        return

    if data == buttons.ASK_GRAB:
        faq_flow.handle_ask_grab_button(organizer, chat_id, None, None, _send_reply_id)
        return

    if data.startswith(buttons.ASK_GRAB_PREFIX):
        raw_ids = data[len(buttons.ASK_GRAB_PREFIX):].split(":", 1)
        if len(raw_ids) != 2:
            faq_flow.prompt_ask_team(organizer_id, chat_id, _send_reply_id)
            return
        try:
            bq_id, orig_msg_id = int(raw_ids[0]), int(raw_ids[1])
        except ValueError:
            faq_flow.prompt_ask_team(organizer_id, chat_id, _send_reply_id)
            return
        faq_flow.handle_ask_grab_button(organizer, chat_id, bq_id, orig_msg_id, _send_reply_id)
        return

    if data.startswith(buttons.ASK_REQ_PREFIX):
        choice = data[len(buttons.ASK_REQ_PREFIX):]
        faq_flow.handle_which_event_choice(organizer, chat_id, choice, conversation, _send_reply_id)
        return

    if data in (buttons.MENU_SEND, buttons.PROPOSAL_UPLOAD):
        _handle_upload_prompt(organizer, conversation, chat_id)
        return

    if data == buttons.MENU_MINE:
        _leave_current_step_to_menu(organizer_id, chat_id, conversation)
        _handle_my_proposals(organizer_id, chat_id)
        return

    if data == buttons.MENU_ASK:
        _leave_current_step_to_menu(organizer_id, chat_id, conversation)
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
