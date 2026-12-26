"""Runs after AI1 finishes reading a PDF and updates proposal_files. Owner: FS3."""
import logging
from typing import Any

from app.bot import buttons, draft_flow, handlers, messages, queue_flow, store
from app.services import limits

logger = logging.getLogger(__name__)


def _send_waiting_id(
    organizer_id: str,
    chat_id: int,
    text: str,
    reply_markup: list[list[dict[str, str]]] | None = None,
) -> int | None:
    return handlers._send_reply_id(
        organizer_id,
        chat_id,
        text,
        reply_markup,
        keep_waiting_on_error=True,
    )


def _upload_or_next_keyboard(organizer_id: str) -> list[list[dict[str, str]]]:
    next_prompt = queue_flow.next_queue_prompt(organizer_id)
    if next_prompt is not None:
        next_file, count = next_prompt
        return buttons.next_file_keyboard(str(next_file.get("file_name") or "proposal.pdf"), count)
    return buttons.upload_another_keyboard()


def _on_proposal_ready(organizer_id: str, chat_id: int, file_row: dict[str, Any]) -> None:
    file_id = file_row["id"]
    draft = store.get_draft_by_file(file_id)
    if not draft:
        store.mark_proposal_file_failed(file_id)
        logger.warning("Draft missing after proposal read")
        handlers._send_reply(
            organizer_id,
            chat_id,
            messages.CANT_READ,
            _upload_or_next_keyboard(organizer_id),
            keep_waiting_on_error=True,
        )
        return

    conversation = store.get_or_create_conversation(organizer_id)
    draft_flow.show_initial_missing_or_summary(
        organizer_id,
        chat_id,
        draft,
        conversation,
        _send_waiting_id,
    )


def after_read(file_id: str) -> None:
    """Notify the organizer once when reading a proposal file finishes."""
    file_row = store.get_proposal_file(file_id)
    if not file_row:
        return

    organizer_id = file_row["organizer_id"]
    organizer = store.get_organizer_by_id(organizer_id)
    if not organizer:
        return

    # Claim atomically so calling after_read twice never sends the message twice.
    if not store.claim_reading_file(organizer_id, file_id):
        return

    chat_id = organizer["tg_chat_id"]
    state = file_row.get("state")

    if state == "failed":
        handlers._send_reply(
            organizer_id,
            chat_id,
            messages.CANT_READ,
            _upload_or_next_keyboard(organizer_id),
            keep_waiting_on_error=True,
        )
        return

    if state == "not_proposal":
        ai_result = file_row.get("ai_result")
        if (
            isinstance(ai_result, dict)
            and ai_result.get("is_proposal") is True
            and ai_result.get("is_single_event") is False
        ):
            text = messages.NOT_ONE_EVENT
        else:
            text = messages.NOT_PROPOSAL

        if limits.wrong_files_limit_reached(organizer_id):
            handlers._send_reply(organizer_id, chat_id, text, keep_waiting_on_error=True)
            handlers._send_reply(
                organizer_id,
                chat_id,
                messages.WRONG_FILES_STOP,
                buttons.back_to_menu_keyboard(),
                keep_waiting_on_error=True,
            )
        else:
            handlers._send_reply(
                organizer_id,
                chat_id,
                text,
                _upload_or_next_keyboard(organizer_id),
                keep_waiting_on_error=True,
            )
        return

    if state == "proposal":
        _on_proposal_ready(organizer_id, chat_id, file_row)
