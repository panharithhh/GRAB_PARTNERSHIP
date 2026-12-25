"""Runs after AI1 finishes reading a PDF and updates proposal_files. Owner: FS3."""
from typing import Any

from app.bot import buttons, handlers, messages, store
from app.services import limits


def _on_proposal_ready(organizer_id: str, chat_id: int, file_row: dict[str, Any]) -> None:
    # TODO FS3 1.4: ask for missing details and show summary.
    return None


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
            buttons.upload_another_keyboard(),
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
            handlers._send_reply(organizer_id, chat_id, text)
            handlers._send_reply(
                organizer_id,
                chat_id,
                messages.WRONG_FILES_STOP,
                buttons.back_to_menu_keyboard(),
            )
        else:
            handlers._send_reply(
                organizer_id,
                chat_id,
                text,
                buttons.upload_another_keyboard(),
            )
        return

    if state == "proposal":
        _on_proposal_ready(organizer_id, chat_id, file_row)
