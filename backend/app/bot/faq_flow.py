"""FAQ buttons, typed questions, Ask Grab and My proposals. Owner: FS3.

Never log organizer names, phone numbers, question text or message text.
"""
import logging
import re
from typing import Any, Callable

from app.ai import match_question as match_question_mod
from app.bot import buttons, group_alert, messages, offer_flow, store

logger = logging.getLogger(__name__)

SendFn = Callable[[str, int, str, list[list[dict[str, str]]] | None], int | None]

MAX_QUESTIONS_PER_DAY = 20
MAX_QUESTION_LEN = 500

ALLOWED_MATCH_LABELS = {
    "answered",
    "partly",
    "unknown",
    "offer",
    "decision",
    "other_grab",
    "off_topic",
    "about_bot",
}

_ACK_WORDS = {"ok", "okay", "thanks", "thank you"}

_PRIVATE_RE = re.compile(
    r"(?:"
    r"\b(?:scores?|scoring|points?|passwords?|passcode|api\s*keys?|secret\s*keys?|access\s*tokens?|bot\s*tokens?)\b"
    r"|\b(?:grab(?:'s|s)?|your|monthly|remaining|available|total|company|team|leftover)\s+budget\b"
    r"|\bbudget\s+(?:left|remaining|limit|available)\b"
    r"|\bhow\s+much\s+budget\s+(?:do\s+you|does\s+grab|is\s+left|left)\b"
    r"|\b(?:other|another)\s+(?:organizer|organizers|applicant|applicants|proposal|proposals|sponsor|sponsors)\b"
    r"|\bsomeone\s+else'?s?\s+(?:proposal|request|event|details?|phone|amount)\b"
    r"|\bwho\s+else\s+(?:applied|sent|submitted)\b"
    r")",
    re.IGNORECASE,
)

_STATUS_RE = re.compile(
    r"(?:"
    r"\b(?:my|our)\s+(?:proposal|request|application)?\s*status\b"
    r"|\bstatus\s+of\s+(?:my|our)\b"
    r"|\bwhat(?:'s|\s+is)\s+(?:my|our|the)\s+(?:proposal\s+|request\s+)?status\b"
    r"|\bwhere\s+is\s+(?:my|our)\s+(?:proposal|request|application)\b"
    r"|\bcheck\s+(?:my|our)\s+(?:status|proposal|request)\b"
    r"|\bany\s+update\s+on\s+(?:my|our)\s+(?:proposal|request)\b"
    r")",
    re.IGNORECASE,
)

_STATUS_TEXT: dict[str, tuple[str, str]] = {
    "submitted": ("With our team for review", "We will reply here soon."),
    "info": ("Needs a few more details", "Please answer our question."),
    "offered": ("Offer sent, waiting for your reply", "Please answer the offer above."),
    "in_discussion": ("In discussion with our team", "We will reply here soon."),
    "expired": ("Offer ended", "Message us if you are still interested."),
    "approved": ("Approved", "Our team will contact you."),
    "declined": ("Declined", "You are welcome to send another event."),
    "closed": ("Closed", "You are welcome to send another event."),
}

_OPEN_OR_APPROVED_STATUSES = {"submitted", "info", "offered", "in_discussion", "expired", "approved"}

_LABEL_REPLIES = {
    "about_bot": messages.WHO,
    "off_topic": messages.OFF_TOPIC,
    "other_grab": messages.OTHER_GRAB,
    "decision": messages.ONLY_TEAM_DECIDES,
}


def is_ack_only(text: str) -> bool:
    """True only when the entire message is 'ok', 'okay', 'thanks', or 'thank you'."""
    cleaned = re.sub(r"\s+", " ", text.strip()).rstrip("!.,?").strip().lower()
    return cleaned in _ACK_WORDS


def is_private_question(text: str) -> bool:
    """True when asking for Grab's budget, scores, passwords, or another organizer's details."""
    return bool(_PRIVATE_RE.search(text))


def is_status_question(text: str) -> bool:
    """True when asking about their own proposal or request status."""
    return bool(_STATUS_RE.search(text))


def read_match_result(raw: Any, valid_ids: set[int]) -> tuple[str, list[int]]:
    """Validate match_question output; anything unexpected or unknown IDs becomes 'unknown'."""
    if not isinstance(raw, dict):
        return "unknown", []
    label = raw.get("label")
    if not isinstance(label, str) or label not in ALLOWED_MATCH_LABELS:
        return "unknown", []
    if label in ("answered", "partly"):
        raw_ids = raw.get("answer_ids")
        if not isinstance(raw_ids, list) or not raw_ids:
            return "unknown", []
        clean_ids: list[int] = []
        for item in raw_ids:
            if isinstance(item, bool) or not isinstance(item, int) or item not in valid_ids:
                return "unknown", []
            if item not in clean_ids:
                clean_ids.append(item)
        return label, clean_ids
    return label, []


def _call_match_question(question: str, answers: list[dict[str, Any]]) -> tuple[str, list[int]]:
    fn = getattr(match_question_mod, "match_question", None)
    if not callable(fn):
        return "unknown", []
    payload = [
        {
            "id": row["id"],
            "question": row["question"],
            "answer": row["answer"],
            "other_words": row.get("other_words") or "",
        }
        for row in answers
    ]
    valid_ids = {int(row["id"]) for row in answers}
    try:
        raw = fn(question, payload)
    except Exception:
        logger.warning("match_question failed")
        return "unknown", []
    return read_match_result(raw, valid_ids)


def format_my_proposals(requests: list[dict[str, Any]]) -> str:
    """Format an organizer's requests with status and next step (never score or staff name)."""
    if not requests:
        return messages.NO_PROPOSALS
    blocks: list[str] = [messages.MY_PROPOSALS]
    for req in requests:
        status = str(req.get("status") or "")
        label, next_step = _STATUS_TEXT.get(status, (status, "We will reply here soon."))
        lines = [f"• {req['name']}", f"  Status: {label}"]
        if status in ("declined", "closed"):
            reason = str(req.get("end_reason") or "").strip()
            if reason:
                lines.append(f"  Reason: {reason}")
        lines.append(f"  Next step: {next_step}")
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks)


def show_my_proposals(organizer_id: str, chat_id: int, send_fn: SendFn) -> None:
    reqs = store.list_requests_for_organizer(organizer_id)
    send_fn(organizer_id, chat_id, format_my_proposals(reqs), buttons.back_to_menu_keyboard())


def show_faq_menu(organizer_id: str, chat_id: int, send_fn: SendFn) -> None:
    all_answers = store.list_bot_answers()
    button_answers = [row for row in all_answers if row.get("show_as_button")]
    send_fn(organizer_id, chat_id, messages.ASK_WHAT, buttons.faq_keyboard(button_answers))


def handle_faq_button(answer_id: int, organizer_id: str, chat_id: int, send_fn: SendFn) -> None:
    row = store.get_bot_answer(answer_id)
    if not row:
        show_faq_menu(organizer_id, chat_id, send_fn)
        return
    send_fn(organizer_id, chat_id, str(row["answer"]), buttons.after_faq_keyboard())


def handle_typed_question(
    organizer_id: str,
    chat_id: int,
    text: str,
    message_id: int,
    send_fn: SendFn,
    *,
    organizer: dict[str, Any] | None = None,
    conversation: dict[str, Any] | None = None,
) -> None:
    """Handle a typed question in strict order, saving once in bot_questions."""
    if is_private_question(text):
        store.save_bot_question(organizer_id=organizer_id, question=text, result="private")
        send_fn(organizer_id, chat_id, messages.CANT_SHARE, buttons.back_to_menu_keyboard())
        return

    if is_status_question(text):
        store.save_bot_question(organizer_id=organizer_id, question=text, result="own_request")
        show_my_proposals(organizer_id, chat_id, send_fn)
        return

    if len(text.strip()) > MAX_QUESTION_LEN:
        saved = store.save_bot_question(organizer_id=organizer_id, question=text, result="unknown")
        send_fn(organizer_id, chat_id, messages.DONT_KNOW, buttons.ask_grab_keyboard(saved["id"], message_id))
        return

    if store.questions_today(organizer_id) >= MAX_QUESTIONS_PER_DAY:
        saved = store.save_bot_question(organizer_id=organizer_id, question=text, result="unknown")
        send_fn(organizer_id, chat_id, messages.DONT_KNOW, buttons.ask_grab_keyboard(saved["id"], message_id))
        return

    answers = store.list_bot_answers()
    by_id = {int(row["id"]): row for row in answers}
    label, answer_ids = _call_match_question(text, answers)

    saved = store.save_bot_question(
        organizer_id=organizer_id,
        question=text,
        result=label,
        answer_ids=answer_ids,
    )

    if label in ("answered", "partly"):
        reply_text = "\n\n".join(str(by_id[aid]["answer"]) for aid in answer_ids)
        if label == "partly":
            send_fn(
                organizer_id,
                chat_id,
                f"{reply_text}\n\n{messages.OTHER_PART}",
                buttons.ask_grab_keyboard(saved["id"], message_id),
            )
        else:
            send_fn(organizer_id, chat_id, reply_text, buttons.after_faq_keyboard())
        return

    if label in _LABEL_REPLIES:
        send_fn(organizer_id, chat_id, _LABEL_REPLIES[label], buttons.back_to_menu_keyboard())
        return

    if label == "offer":
        org = organizer or store.get_organizer_by_id(organizer_id)
        conv = conversation or store.get_or_create_conversation(organizer_id)
        if org is not None:
            _handle_typed_offer(org, chat_id, text, message_id, saved["id"], conv, send_fn)
            return

    send_fn(organizer_id, chat_id, messages.DONT_KNOW, buttons.ask_grab_keyboard(saved["id"], message_id))


def handle_draft_question(
    organizer_id: str,
    chat_id: int,
    text: str,
    send_fn: SendFn,
) -> None:
    """Answer a question ending with '?' during draft_missing (never starts Ask Grab)."""
    if is_private_question(text):
        store.save_bot_question(organizer_id=organizer_id, question=text, result="private")
        send_fn(organizer_id, chat_id, messages.CANT_SHARE, None)
        return

    if is_status_question(text):
        store.save_bot_question(organizer_id=organizer_id, question=text, result="own_request")
        reqs = store.list_requests_for_organizer(organizer_id)
        send_fn(organizer_id, chat_id, format_my_proposals(reqs), None)
        return

    if len(text.strip()) > MAX_QUESTION_LEN or store.questions_today(organizer_id) >= MAX_QUESTIONS_PER_DAY:
        store.save_bot_question(organizer_id=organizer_id, question=text, result="unknown")
        send_fn(organizer_id, chat_id, messages.ASK_LATER, None)
        return

    answers = store.list_bot_answers()
    by_id = {int(row["id"]): row for row in answers}
    label, answer_ids = _call_match_question(text, answers)
    store.save_bot_question(
        organizer_id=organizer_id,
        question=text,
        result=label,
        answer_ids=answer_ids,
    )

    if label in ("answered", "partly"):
        reply_text = "\n\n".join(str(by_id[aid]["answer"]) for aid in answer_ids)
        if label == "partly":
            reply_text = f"{reply_text}\n\n{messages.ASK_LATER}"
        send_fn(organizer_id, chat_id, reply_text, None)
        return

    if label in _LABEL_REPLIES:
        send_fn(organizer_id, chat_id, _LABEL_REPLIES[label], None)
        return

    if label == "offer":
        send_fn(organizer_id, chat_id, messages.OFFER_IN_FORM, None)
        return

    send_fn(organizer_id, chat_id, messages.ASK_LATER, None)


def _forward_typed_offer_to_staff(
    organizer: dict[str, Any],
    chat_id: int,
    message_id: int,
    bot_question_id: int | None,
    request_id: str | None,
    send_fn: SendFn,
) -> None:
    organizer_id = organizer["id"]
    store.update_conversation(organizer_id, step="menu", remove_keys=("ask_grab",))

    # One conditional update: flips needs_reply false -> true, sets kind='typed_offer' and request_id.
    if not store.claim_message_for_staff(
        message_id,
        organizer_id,
        request_id=request_id,
        kind="typed_offer",
    ):
        return

    if bot_question_id is not None:
        store.mark_bot_question_sent(bot_question_id, organizer_id)

    send_fn(organizer_id, chat_id, messages.TYPED_OFFER_SENT, buttons.back_to_menu_keyboard())

    try:
        if request_id is not None:
            group_alert.send_event_alert(messages.GROUP_TYPED_OFFER, request_id)
        else:
            group_alert.send_question_alert(organizer.get("contact_name"), organizer.get("org_name"))
    except Exception:
        logger.warning("Failed to send typed offer group alert")


def _apply_typed_offer_for_request(
    organizer: dict[str, Any],
    chat_id: int,
    typed_text: str,
    message_id: int,
    bot_question_id: int | None,
    request_row: dict[str, Any],
    conversation: dict[str, Any],
    send_fn: SendFn,
) -> None:
    # Re-read open offer from the database in case it ended while the organizer was choosing.
    open_offer = store.get_open_offer_for_request(request_row["id"])
    if open_offer and offer_flow.start_counter_from_typed_offer(
        open_offer["id"],
        organizer["id"],
        chat_id,
        typed_text,
        conversation,
        send_fn,
    ):
        return
    _forward_typed_offer_to_staff(
        organizer,
        chat_id,
        message_id,
        bot_question_id,
        request_row["id"],
        send_fn,
    )


def _handle_typed_offer(
    organizer: dict[str, Any],
    chat_id: int,
    typed_text: str,
    message_id: int,
    bot_question_id: int,
    conversation: dict[str, Any],
    send_fn: SendFn,
) -> None:
    organizer_id = organizer["id"]
    open_reqs = store.list_open_or_approved_requests(organizer_id)
    if not open_reqs:
        send_fn(organizer_id, chat_id, messages.TYPED_OFFER_NO_REQUEST, buttons.send_proposal_keyboard())
        return
    if len(open_reqs) == 1:
        _apply_typed_offer_for_request(
            organizer,
            chat_id,
            typed_text,
            message_id,
            bot_question_id,
            open_reqs[0],
            conversation,
            send_fn,
        )
        return
    store.update_conversation(
        organizer_id,
        step="ask_pick",
        data_updates={
            "ask_grab": {
                "message_id": message_id,
                "bot_question_id": bot_question_id,
                "is_typed_offer": True,
            }
        },
    )
    send_fn(organizer_id, chat_id, messages.WHICH_EVENT, buttons.which_event_keyboard(open_reqs))


def _send_to_staff(
    organizer: dict[str, Any],
    chat_id: int,
    message_id: int,
    bot_question_id: int | None,
    request_id: str | None,
    send_fn: SendFn,
) -> None:
    organizer_id = organizer["id"]
    store.update_conversation(organizer_id, step="menu", remove_keys=("ask_grab",))

    # Flip needs_reply from false to true atomically so two taps send only once.
    if not store.claim_message_for_staff(message_id, organizer_id, request_id=request_id):
        return

    if bot_question_id is not None:
        store.mark_bot_question_sent(bot_question_id, organizer_id)

    # TODO FS3 3.1: TEAM_BUSY after 5 minutes needs the timer.
    send_fn(organizer_id, chat_id, messages.TEAM_WILL_REPLY, buttons.back_to_menu_keyboard())

    try:
        group_alert.send_question_alert(organizer.get("contact_name"), organizer.get("org_name"))
    except Exception:
        logger.warning("Failed to send GROUP_QUESTION alert")


def _ask_event_or_send(
    organizer: dict[str, Any],
    chat_id: int,
    message_id: int,
    bot_question_id: int | None,
    send_fn: SendFn,
) -> None:
    organizer_id = organizer["id"]
    open_reqs = store.list_open_or_approved_requests(organizer_id)
    if len(open_reqs) >= 2:
        store.update_conversation(
            organizer_id,
            step="ask_pick",
            data_updates={"ask_grab": {"message_id": message_id, "bot_question_id": bot_question_id}},
        )
        send_fn(organizer_id, chat_id, messages.WHICH_EVENT, buttons.which_event_keyboard(open_reqs))
        return
    req_id = open_reqs[0]["id"] if len(open_reqs) == 1 else None
    _send_to_staff(organizer, chat_id, message_id, bot_question_id, req_id, send_fn)


def prompt_ask_team(organizer_id: str, chat_id: int, send_fn: SendFn) -> None:
    store.update_conversation(organizer_id, step="ask_team", remove_keys=("ask_grab",))
    send_fn(organizer_id, chat_id, messages.ASK_TEAM, buttons.back_to_menu_keyboard())


def handle_ask_grab_button(
    organizer: dict[str, Any],
    chat_id: int,
    bot_question_id: int | None,
    message_id: int | None,
    send_fn: SendFn,
) -> None:
    organizer_id = organizer["id"]
    if message_id is None:
        prompt_ask_team(organizer_id, chat_id, send_fn)
        return

    msg = store.get_message_by_id(message_id)
    if not msg or msg.get("organizer_id") != organizer_id or msg.get("sender") != "organizer":
        prompt_ask_team(organizer_id, chat_id, send_fn)
        return
    if msg.get("needs_reply"):
        # Already sent to staff; second tap does nothing.
        return

    _ask_event_or_send(organizer, chat_id, message_id, bot_question_id, send_fn)


def handle_ask_team_text(
    organizer: dict[str, Any],
    chat_id: int,
    message_id: int,
    send_fn: SendFn,
) -> None:
    _ask_event_or_send(organizer, chat_id, message_id, None, send_fn)


def handle_which_event_choice(
    organizer: dict[str, Any],
    chat_id: int,
    choice: str,
    conversation: dict[str, Any],
    send_fn: SendFn,
) -> None:
    organizer_id = organizer["id"]
    data = conversation.get("data") if isinstance(conversation.get("data"), dict) else {}
    pending = data.get("ask_grab")
    if not isinstance(pending, dict) or not isinstance(pending.get("message_id"), int):
        prompt_ask_team(organizer_id, chat_id, send_fn)
        return

    message_id = pending["message_id"]
    bot_question_id = pending.get("bot_question_id")
    msg = store.get_message_by_id(message_id)
    if not msg or msg.get("organizer_id") != organizer_id or msg.get("sender") != "organizer":
        prompt_ask_team(organizer_id, chat_id, send_fn)
        return

    is_typed_offer = bool(pending.get("is_typed_offer"))
    request_row: dict[str, Any] | None = None
    request_id: str | None = None
    if choice != "other":
        req = store.get_request_by_id(choice)
        if not req or req.get("organizer_id") != organizer_id or req.get("status") not in _OPEN_OR_APPROVED_STATUSES:
            prompt_ask_team(organizer_id, chat_id, send_fn)
            return
        request_row = req
        request_id = req["id"]

    if is_typed_offer:
        if request_row is None:
            _forward_typed_offer_to_staff(organizer, chat_id, message_id, bot_question_id, None, send_fn)
            return
        _apply_typed_offer_for_request(
            organizer,
            chat_id,
            str(msg.get("body") or ""),
            message_id,
            bot_question_id,
            request_row,
            conversation,
            send_fn,
        )
        return

    _send_to_staff(organizer, chat_id, message_id, bot_question_id, request_id, send_fn)
