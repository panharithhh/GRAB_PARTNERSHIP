"""Queue flow for handling multiple PDFs one by one. Owner: FS3.

Never log organizer names, phone numbers, file names or message text.
"""
import hashlib
import logging
from typing import Any, Callable
from uuid import uuid4

from app.bot import buttons, messages, store
from app.services import limits, storage, telegram
from app.services.storage import StorageError
from app.services.telegram import FileTooLargeError, TelegramError

logger = logging.getLogger(__name__)

SendFn = Callable[[str, int, str, list[list[dict[str, str]]] | None], int | None]
RepeatDraftFn = Callable[[str, int, dict[str, Any], dict[str, Any], SendFn], None]
ClearSummaryFn = Callable[[int, dict[str, Any]], None]

PENDING_DATA_KEYS = ("pending_pdf", "another_message_id")
DRAFT_DATA_KEYS = ("last_missing", "summary_message_id", "edit_field")


def clear_another_buttons(chat_id: int, conversation: dict[str, Any]) -> None:
    """Remove buttons from an earlier ANOTHER_PROPOSAL prompt if one exists."""
    data = conversation.get("data") if isinstance(conversation.get("data"), dict) else {}
    old_id = data.get("another_message_id")
    if isinstance(old_id, int):
        try:
            telegram.remove_buttons(chat_id, old_id)
        except TelegramError:
            pass


def next_queue_prompt(organizer_id: str) -> tuple[dict[str, Any], int] | None:
    """Return (oldest_queued_file, total_count) if the line is non-empty and wrong limit is not hit."""
    queued = store.list_queued_files(organizer_id)
    if not queued:
        return None
    if limits.wrong_files_limit_reached(organizer_id):
        return None
    return queued[0], len(queued)


def enqueue_downloaded_pdf(
    organizer_id: str,
    chat_id: int,
    file_name: str,
    data: bytes,
    send_fn: SendFn,
    *,
    send_back_button_on_error: bool = True,
) -> bool:
    """Save a verified PDF to R2 and insert proposal_files(state='waiting') with no job."""
    file_id = str(uuid4())
    error_markup = buttons.back_to_menu_keyboard() if send_back_button_on_error else None
    try:
        r2_key = storage.save_pdf(organizer_id, file_id, data)
    except (StorageError, Exception):
        logger.warning("Failed to save queued PDF to storage")
        send_fn(organizer_id, chat_id, messages.CANT_READ, error_markup)
        return False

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
        logger.warning("Failed to record queued PDF row")
        send_fn(organizer_id, chat_id, messages.CANT_READ, error_markup)
        return False

    over_limit, max_per_day = limits.proposal_over_daily_limit(organizer_id)
    if over_limit:
        store.mark_proposal_file_failed(file_id)
        send_fn(
            organizer_id,
            chat_id,
            messages.FILE_TOMORROW.format(max=max_per_day, file=file_name),
            error_markup,
        )
        return False

    return True


def maybe_send_one_by_one(
    organizer_id: str,
    chat_id: int,
    media_group_id: str,
    send_fn: SendFn,
    *,
    with_back_button: bool = False,
) -> bool:
    """Send ONE_BY_ONE at most once for a media group. Returns True if sent."""
    if not store.try_mark_one_by_one_sent(organizer_id, media_group_id):
        return False
    markup = buttons.back_to_menu_keyboard() if with_back_button else None
    send_fn(organizer_id, chat_id, messages.ONE_BY_ONE, markup)
    return True


MAX_FILE_NAME_LEN = 100


def clean_file_name(raw_name: Any) -> str:
    """Remove control characters/newlines and cap length at 100 characters."""
    if not isinstance(raw_name, str):
        return "proposal.pdf"
    no_ctrl = "".join(" " if ord(ch) < 32 or ord(ch) == 127 else ch for ch in raw_name)
    cleaned = " ".join(no_ctrl.split()).strip()
    if not cleaned:
        return "proposal.pdf"
    return cleaned[:MAX_FILE_NAME_LEN].rstrip()


def _download_checked_pdf(
    organizer_id: str,
    chat_id: int,
    pending: dict[str, Any],
    send_fn: SendFn,
) -> tuple[str, bytes] | None:
    tg_file_id = pending.get("tg_file_id")
    file_name = clean_file_name(pending.get("file_name"))

    if not isinstance(tg_file_id, str) or not tg_file_id:
        send_fn(organizer_id, chat_id, messages.CANT_READ, None)
        return None

    try:
        data = telegram.download_file(tg_file_id)
    except FileTooLargeError:
        send_fn(organizer_id, chat_id, messages.TOO_BIG, None)
        return None
    except TelegramError:
        send_fn(organizer_id, chat_id, messages.CANT_READ, None)
        return None

    if not data or not data.startswith(b"%PDF-"):
        send_fn(organizer_id, chat_id, messages.NOT_PDF, None)
        return None

    return file_name, data


def _check_limits_or_notify(
    organizer_id: str,
    chat_id: int,
    send_fn: SendFn,
) -> bool:
    limit_result = limits.check_upload_limit(organizer_id)
    if limit_result.allowed:
        return True
    if limit_result.reason == "wrong_files":
        send_fn(organizer_id, chat_id, messages.WRONG_FILES_STOP, None)
    else:
        send_fn(
            organizer_id,
            chat_id,
            messages.DAILY_LIMIT.format(max=limit_result.max_proposals_per_day),
            None,
        )
    return False


def _restore_old_draft_step(
    organizer_id: str,
    chat_id: int,
    open_draft: dict[str, Any],
    old_conversation: dict[str, Any],
    send_fn: SendFn,
    repeat_draft_fn: RepeatDraftFn,
) -> None:
    old_step = old_conversation.get("step")
    if isinstance(old_step, str) and old_step in ("draft_missing", "draft_summary", "draft_edit_pick", "draft_edit"):
        store.set_step(organizer_id, old_step)
    repeat_draft_fn(organizer_id, chat_id, open_draft, old_conversation, send_fn)


def handle_another_choice(
    choice: str,
    organizer_id: str,
    chat_id: int,
    message_id: int | None,
    conversation: dict[str, Any],
    send_fn: SendFn,
    repeat_draft_fn: RepeatDraftFn,
    clear_summary_fn: ClearSummaryFn,
    show_menu_fn: Callable[[str, int, str], None],
) -> None:
    """Handle Yes (do next), Replace, or Cancel on the ANOTHER_PROPOSAL prompt."""
    conv_data = conversation.get("data") if isinstance(conversation.get("data"), dict) else {}
    newest_id = conv_data.get("another_message_id")
    pending = conv_data.get("pending_pdf")

    # Ignore taps on an older ANOTHER_PROPOSAL message.
    if newest_id is not None and message_id != newest_id:
        return

    open_draft = store.get_open_draft(organizer_id)
    if not open_draft:
        store.update_conversation(organizer_id, remove_keys=PENDING_DATA_KEYS)
        show_menu_fn(organizer_id, chat_id, messages.MENU)
        return

    if choice == buttons.QUEUE_CANCEL:
        store.update_conversation(organizer_id, remove_keys=PENDING_DATA_KEYS)
        fresh_conv = store.get_or_create_conversation(organizer_id)
        repeat_draft_fn(organizer_id, chat_id, open_draft, fresh_conv, send_fn)
        return

    if not isinstance(pending, dict):
        store.update_conversation(organizer_id, remove_keys=PENDING_DATA_KEYS)
        fresh_conv = store.get_or_create_conversation(organizer_id)
        repeat_draft_fn(organizer_id, chat_id, open_draft, fresh_conv, send_fn)
        return

    if choice == buttons.QUEUE_NEXT:
        store.update_conversation(organizer_id, remove_keys=PENDING_DATA_KEYS)
        if not _check_limits_or_notify(organizer_id, chat_id, send_fn):
            fresh_conv = store.get_or_create_conversation(organizer_id)
            repeat_draft_fn(organizer_id, chat_id, open_draft, fresh_conv, send_fn)
            return

        downloaded = _download_checked_pdf(organizer_id, chat_id, pending, send_fn)
        if downloaded is None:
            fresh_conv = store.get_or_create_conversation(organizer_id)
            repeat_draft_fn(organizer_id, chat_id, open_draft, fresh_conv, send_fn)
            return

        file_name, data = downloaded
        ok = enqueue_downloaded_pdf(
            organizer_id,
            chat_id,
            file_name,
            data,
            send_fn,
            send_back_button_on_error=False,
        )
        if ok:
            send_fn(organizer_id, chat_id, messages.DO_NEXT, None)
        fresh_conv = store.get_or_create_conversation(organizer_id)
        repeat_draft_fn(organizer_id, chat_id, open_draft, fresh_conv, send_fn)
        return

    if choice == buttons.QUEUE_REPLACE:
        # Order: check limits -> download -> check & save new file -> drop old draft -> add job.
        if not _check_limits_or_notify(organizer_id, chat_id, send_fn):
            store.update_conversation(organizer_id, remove_keys=PENDING_DATA_KEYS)
            fresh_conv = store.get_or_create_conversation(organizer_id)
            repeat_draft_fn(organizer_id, chat_id, open_draft, fresh_conv, send_fn)
            return

        downloaded = _download_checked_pdf(organizer_id, chat_id, pending, send_fn)
        if downloaded is None:
            store.update_conversation(organizer_id, remove_keys=PENDING_DATA_KEYS)
            fresh_conv = store.get_or_create_conversation(organizer_id)
            repeat_draft_fn(organizer_id, chat_id, open_draft, fresh_conv, send_fn)
            return

        file_name, data = downloaded
        new_file_id = str(uuid4())
        if not store.try_set_reading_state(organizer_id, new_file_id):
            store.update_conversation(organizer_id, remove_keys=PENDING_DATA_KEYS)
            send_fn(organizer_id, chat_id, messages.STILL_READING, buttons.back_to_menu_keyboard())
            return

        try:
            r2_key = storage.save_pdf(organizer_id, new_file_id, data)
        except (StorageError, Exception):
            store.claim_reading_file(organizer_id, new_file_id)
            store.update_conversation(organizer_id, remove_keys=PENDING_DATA_KEYS)
            send_fn(organizer_id, chat_id, messages.CANT_READ, None)
            _restore_old_draft_step(organizer_id, chat_id, open_draft, conversation, send_fn, repeat_draft_fn)
            return

        try:
            store.create_proposal_file(
                file_id=new_file_id,
                organizer_id=organizer_id,
                r2_key=r2_key,
                file_name=file_name,
                num_bytes=len(data),
                sha256=hashlib.sha256(data).hexdigest(),
            )
        except Exception:
            store.claim_reading_file(organizer_id, new_file_id)
            store.update_conversation(organizer_id, remove_keys=PENDING_DATA_KEYS)
            send_fn(organizer_id, chat_id, messages.CANT_READ, None)
            _restore_old_draft_step(organizer_id, chat_id, open_draft, conversation, send_fn, repeat_draft_fn)
            return

        over_limit, max_per_day = limits.proposal_over_daily_limit(organizer_id)
        if over_limit:
            store.mark_proposal_file_failed(new_file_id)
            store.claim_reading_file(organizer_id, new_file_id)
            store.update_conversation(organizer_id, remove_keys=PENDING_DATA_KEYS)
            send_fn(
                organizer_id,
                chat_id,
                messages.FILE_TOMORROW.format(max=max_per_day, file=file_name),
                None,
            )
            _restore_old_draft_step(organizer_id, chat_id, open_draft, conversation, send_fn, repeat_draft_fn)
            return

        try:
            store.drop_draft(open_draft["id"])
        except Exception:
            store.mark_proposal_file_failed(new_file_id)
            store.claim_reading_file(organizer_id, new_file_id)
            store.update_conversation(organizer_id, remove_keys=PENDING_DATA_KEYS)
            send_fn(organizer_id, chat_id, messages.CANT_READ, None)
            _restore_old_draft_step(organizer_id, chat_id, open_draft, conversation, send_fn, repeat_draft_fn)
            return

        try:
            store.queue_read_proposal_job(new_file_id)
        except Exception:
            store.reopen_draft(open_draft["id"])
            store.mark_proposal_file_failed(new_file_id)
            store.claim_reading_file(organizer_id, new_file_id)
            store.update_conversation(organizer_id, remove_keys=PENDING_DATA_KEYS)
            send_fn(organizer_id, chat_id, messages.CANT_READ, None)
            _restore_old_draft_step(organizer_id, chat_id, open_draft, conversation, send_fn, repeat_draft_fn)
            return

        clear_summary_fn(chat_id, conversation)
        store.update_conversation(
            organizer_id,
            step="reading",
            remove_keys=DRAFT_DATA_KEYS + PENDING_DATA_KEYS,
        )
        if send_fn(organizer_id, chat_id, messages.READING, None) is None:
            logger.warning("Failed to send READING message after replace")


def handle_next_button(
    organizer_id: str,
    chat_id: int,
    conversation: dict[str, Any],
    send_fn: SendFn,
    repeat_draft_fn: RepeatDraftFn,
    show_menu_fn: Callable[[str, int, str], None],
) -> None:
    """Start reading the oldest queued PDF. Two taps start it only once."""
    open_draft = store.get_open_draft(organizer_id)
    if open_draft:
        repeat_draft_fn(organizer_id, chat_id, open_draft, conversation, send_fn)
        return

    conv_data = conversation.get("data") if isinstance(conversation.get("data"), dict) else {}
    reading_id = conv_data.get("reading_file_id")
    if isinstance(reading_id, str) and reading_id:
        from app.bot import after_read

        if after_read.recover_stuck_reading(organizer_id, reading_id):
            return
        send_fn(organizer_id, chat_id, messages.STILL_READING, buttons.back_to_menu_keyboard())
        return

    if limits.wrong_files_limit_reached(organizer_id):
        send_fn(organizer_id, chat_id, messages.WRONG_FILES_STOP, buttons.back_to_menu_keyboard())
        return

    queued = store.list_queued_files(organizer_id)
    if not queued:
        show_menu_fn(organizer_id, chat_id, messages.MENU)
        return

    next_file = queued[0]
    next_id = str(next_file["id"])
    if not store.try_set_reading_state(organizer_id, next_id):
        return

    if not store.try_queue_read_proposal_job(next_id):
        store.claim_reading_file(organizer_id, next_id)
        return

    if send_fn(organizer_id, chat_id, messages.READING, None) is None:
        logger.warning("Failed to send READING message for next queued file")
