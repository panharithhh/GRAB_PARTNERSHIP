"""Missing details, summary, Edit and Confirm flow for proposal drafts. Owner: FS3.

Never log organizer names, phone numbers, event details or message text.
"""
from copy import deepcopy
import datetime
import logging
from typing import Any, Callable

from app.bot import buttons, faq_flow, messages, parse_answers, queue_flow, store
from app.services import supabase, telegram
from app.services.telegram import TelegramError

logger = logging.getLogger(__name__)

SendFn = Callable[[str, int, str, list[list[dict[str, str]]] | None], int | None]

DRAFT_STEPS = {"draft_missing", "draft_summary", "draft_edit_pick", "draft_edit"}
DRAFT_DATA_KEYS = ("last_missing", "summary_message_id", "edit_field")


def normalize_fields(raw_fields: dict[str, Any] | None) -> dict[str, Any]:
    """Normalize draft fields shape without guessing any missing values."""
    fields = deepcopy(raw_fields) if isinstance(raw_fields, dict) else {}
    if not fields.get("event_type") and fields.get("type"):
        fields["event_type"] = fields["type"]
    fields.pop("type", None)
    if not fields.get("event_date") and fields.get("date"):
        fields["event_date"] = fields["date"]
    fields.pop("date", None)

    raw_pkgs = fields.get("packages")
    pkgs: list[dict[str, Any]] = []
    if isinstance(raw_pkgs, list):
        for pkg in raw_pkgs:
            if isinstance(pkg, dict):
                pkgs.append(
                    {
                        "name": str(pkg.get("name") or "").strip(),
                        "amount": pkg.get("amount"),
                        "includes": str(pkg.get("includes") or "").strip(),
                    }
                )
    fields["packages"] = pkgs
    fields["support_note"] = str(fields.get("support_note") or "").strip()
    return fields


def _is_valid_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def compute_missing(
    fields: dict[str, Any],
    *,
    today: datetime.date | None = None,
) -> tuple[list[str], bool]:
    """Compute missing keys from drafts.fields.

    Returns (missing_keys, had_past_or_invalid_date).
    """
    ref_today = today or parse_answers.today_cambodia()
    missing: list[str] = []
    had_bad_date = False

    for text_key in ("name", "event_type", "city"):
        val = fields.get(text_key)
        if not isinstance(val, str) or not val.strip():
            missing.append(text_key)

    raw_date = fields.get("event_date")
    if raw_date is None or (isinstance(raw_date, str) and not raw_date.strip()):
        missing.append("event_date")
    else:
        try:
            dt = (
                raw_date
                if isinstance(raw_date, datetime.date)
                else datetime.date.fromisoformat(str(raw_date).strip())
            )
            if dt <= ref_today:
                missing.append("event_date")
                had_bad_date = True
            else:
                fields["event_date"] = dt.isoformat()
        except ValueError:
            missing.append("event_date")
            had_bad_date = True

    venue = fields.get("venue")
    if not isinstance(venue, str) or not venue.strip():
        missing.append("venue")

    people = fields.get("people")
    if not isinstance(people, int) or isinstance(people, bool) or people <= 0:
        missing.append("people")

    packages = fields.get("packages") or []
    if packages:
        for idx, pkg in enumerate(packages):
            amt = pkg.get("amount")
            if not _is_valid_number(amt) or float(amt) < 0:
                missing.append(f"package_price:{idx}")
    else:
        amt = fields.get("support_amount")
        note = str(fields.get("support_note") or "").strip()
        if not _is_valid_number(amt):
            missing.append("support")
        elif float(amt) < 0 or (float(amt) == 0 and not note):
            missing.append("support")

    return missing, had_bad_date


def sync_draft_missing(
    draft: dict[str, Any],
    *,
    today: datetime.date | None = None,
) -> tuple[dict[str, Any], list[str], bool]:
    """Recompute drafts.missing from drafts.fields and persist both."""
    fields = normalize_fields(draft.get("fields"))
    missing, had_bad_date = compute_missing(fields, today=today)
    updated = store.update_draft(draft["id"], fields, missing)
    return {**draft, **updated, "fields": fields, "missing": missing}, missing, had_bad_date


def _package_name(packages: list[dict[str, Any]], idx: int) -> str:
    if 0 <= idx < len(packages):
        name = str(packages[idx].get("name") or "").strip()
        if name:
            return name
    return f"Package {idx + 1}"


def missing_item_prompt(key: str, packages: list[dict[str, Any]]) -> str:
    """Text for one line of a missing-details list."""
    if key == "name":
        return messages.ASK_EVENT_NAME
    if key == "event_type":
        return messages.ASK_EVENT_TYPE
    if key == "city":
        return messages.ASK_CITY
    if key == "event_date":
        return messages.ASK_DATE
    if key == "venue":
        return messages.ASK_VENUE
    if key == "people":
        return messages.ASK_PEOPLE
    if key == "support":
        return messages.SUPPORT_QUESTION
    if key.startswith("package_price:"):
        idx = int(key.split(":", 1)[1])
        return messages.PACKAGE_PRICE.format(package=_package_name(packages, idx))
    return messages.SHORT_ANSWER


def edit_item_prompt(key: str, packages: list[dict[str, Any]]) -> str:
    """Question asked when editing a single field."""
    if key.startswith("package_price:"):
        idx = int(key.split(":", 1)[1])
        return messages.ASK_PACKAGE_PRICE.format(package=_package_name(packages, idx))
    return missing_item_prompt(key, packages)


def format_initial_missing(
    missing: list[str],
    packages: list[dict[str, Any]],
    *,
    had_past_date: bool = False,
) -> str:
    header = messages.ONE_MISSING if len(missing) == 1 else messages.MISSING
    lines = [f"{i}. {missing_item_prompt(k, packages)}" for i, k in enumerate(missing, start=1)]
    body = f"{header}\n" + "\n".join(lines)
    if had_past_date:
        return f"{messages.WRONG_DATE}\n\n{body}"
    return body


def format_still_missing(
    missing: list[str],
    packages: list[dict[str, Any]],
    *,
    errors: list[str] | None = None,
    saved_any: bool = False,
) -> str:
    lines = [f"{i}. {missing_item_prompt(k, packages)}" for i, k in enumerate(missing, start=1)]
    still_block = f"{messages.STILL_MISSING}\n" + "\n".join(lines)
    if errors:
        lead = "\n".join(errors)
        return f"{lead}\n\n{still_block}"
    if saved_any:
        return f"{messages.THANK_YOU}\n\n{still_block}"
    return still_block


def format_usd(amount: int | float) -> str:
    val = float(amount)
    if val.is_integer():
        return f"${int(round(val)):,}"
    return f"${val:,.2f}"


def format_summary(fields: dict[str, Any]) -> str:
    dt = datetime.date.fromisoformat(str(fields["event_date"]).strip())
    date_line = f"{dt.day} {dt.strftime('%B %Y')}"
    people_line = f"{int(fields['people']):,} people"

    packages = fields.get("packages") or []
    if packages:
        pkg_lines = [f"• {pkg['name']}, {format_usd(pkg['amount'])}" for pkg in packages]
        support_block = "Packages:\n" + "\n".join(pkg_lines)
    else:
        amt = float(fields["support_amount"])
        note = str(fields.get("support_note") or "").strip()
        if amt == 0:
            support_block = f"Support: no money, {note}"
        elif note:
            support_block = f"Support: {format_usd(amt)}, {note}"
        else:
            support_block = f"Support: {format_usd(amt)}"

    return "\n".join(
        [
            messages.CHECK_DETAILS,
            "",
            str(fields["name"]).strip(),
            f"{str(fields['event_type']).strip()} in {str(fields['city']).strip()}",
            date_line,
            str(fields["venue"]).strip(),
            people_line,
            support_block,
        ]
    )


def clear_old_summary_buttons(chat_id: int, conversation: dict[str, Any]) -> None:
    data = conversation.get("data") if isinstance(conversation.get("data"), dict) else {}
    old_id = data.get("summary_message_id")
    if isinstance(old_id, int):
        try:
            telegram.remove_buttons(chat_id, old_id)
        except TelegramError:
            pass


def show_summary(
    organizer_id: str,
    chat_id: int,
    draft: dict[str, Any],
    conversation: dict[str, Any],
    send_fn: SendFn,
) -> None:
    clear_old_summary_buttons(chat_id, conversation)
    text = format_summary(draft["fields"])
    tg_msg_id = send_fn(
        organizer_id,
        chat_id,
        text,
        buttons.summary_keyboard(draft["id"]),
    )
    store.update_conversation(
        organizer_id,
        step="draft_summary",
        data_updates={"summary_message_id": tg_msg_id} if tg_msg_id is not None else {},
        remove_keys=("last_missing", "edit_field")
        if tg_msg_id is not None
        else ("last_missing", "edit_field", "summary_message_id"),
    )


def show_initial_missing_or_summary(
    organizer_id: str,
    chat_id: int,
    draft: dict[str, Any],
    conversation: dict[str, Any],
    send_fn: SendFn,
) -> None:
    draft, missing, had_past_date = sync_draft_missing(draft)
    if not missing:
        show_summary(organizer_id, chat_id, draft, conversation, send_fn)
        return

    clear_old_summary_buttons(chat_id, conversation)
    packages = draft["fields"].get("packages") or []
    store.update_conversation(
        organizer_id,
        step="draft_missing",
        data_updates={"last_missing": missing},
        remove_keys=("summary_message_id", "edit_field"),
    )
    send_fn(
        organizer_id,
        chat_id,
        format_initial_missing(missing, packages, had_past_date=had_past_date),
        buttons.back_to_menu_keyboard(),
    )


def repeat_current_step(
    organizer_id: str,
    chat_id: int,
    draft: dict[str, Any],
    conversation: dict[str, Any],
    send_fn: SendFn,
) -> None:
    step = conversation.get("step") or "menu"
    data = conversation.get("data") if isinstance(conversation.get("data"), dict) else {}
    fields = normalize_fields(draft.get("fields"))
    packages = fields.get("packages") or []

    if step == "draft_edit" and isinstance(data.get("edit_field"), str):
        send_fn(
            organizer_id,
            chat_id,
            edit_item_prompt(data["edit_field"], packages),
            buttons.back_to_menu_keyboard(),
        )
        return

    if step == "draft_edit_pick":
        send_fn(
            organizer_id,
            chat_id,
            messages.EDIT_WHICH,
            buttons.edit_fields_keyboard(packages),
        )
        return

    show_initial_missing_or_summary(organizer_id, chat_id, draft, conversation, send_fn)


def handle_draft_text(
    organizer_id: str,
    chat_id: int,
    text: str,
    draft: dict[str, Any],
    conversation: dict[str, Any],
    send_fn: SendFn,
) -> None:
    step = conversation.get("step") or "menu"
    data = conversation.get("data") if isinstance(conversation.get("data"), dict) else {}

    if parse_answers.is_question(text):
        if step == "draft_missing":
            faq_flow.handle_draft_question(organizer_id, chat_id, text, send_fn)
        repeat_current_step(organizer_id, chat_id, draft, conversation, send_fn)
        return

    draft, current_missing, _ = sync_draft_missing(draft)
    fields = draft["fields"]
    packages = fields.get("packages") or []
    cities, event_types = store.get_active_lists()

    if step == "draft_edit" and isinstance(data.get("edit_field"), str):
        edit_key = data["edit_field"]
        parsed = parse_answers.parse_draft_answers(
            text,
            [edit_key],
            cities=cities,
            event_types=event_types,
            packages=packages,
            existing_support_note=str(fields.get("support_note") or ""),
            is_edit=True,
        )
        if parsed.errors or not parsed.saved_any:
            reasons = "\n".join(parsed.errors or [messages.SHORT_ANSWER])
            prompt = edit_item_prompt(edit_key, packages)
            send_fn(
                organizer_id,
                chat_id,
                f"{reasons}\n\n{prompt}",
                buttons.back_to_menu_keyboard(),
            )
            return

        fields.update(parsed.field_updates)
        for pkg_idx, price in parsed.package_prices.items():
            if 0 <= pkg_idx < len(packages):
                packages[pkg_idx]["amount"] = price
        draft["fields"] = fields
        draft, still_missing, _ = sync_draft_missing(draft)
        if still_missing:
            store.update_conversation(
                organizer_id,
                step="draft_missing",
                data_updates={"last_missing": still_missing},
                remove_keys=("edit_field", "summary_message_id"),
            )
            send_fn(
                organizer_id,
                chat_id,
                format_still_missing(still_missing, packages, saved_any=True),
                buttons.back_to_menu_keyboard(),
            )
            return
        show_summary(organizer_id, chat_id, draft, conversation, send_fn)
        return

    if step in ("draft_summary", "draft_edit_pick"):
        repeat_current_step(organizer_id, chat_id, draft, conversation, send_fn)
        return

    # step == "draft_missing"
    last_missing = data.get("last_missing")
    expected = (
        [k for k in last_missing if isinstance(k, str)]
        if isinstance(last_missing, list) and last_missing
        else current_missing
    )
    if not expected:
        show_summary(organizer_id, chat_id, draft, conversation, send_fn)
        return

    parsed = parse_answers.parse_draft_answers(
        text,
        expected,
        cities=cities,
        event_types=event_types,
        packages=packages,
        existing_support_note=str(fields.get("support_note") or ""),
        is_edit=False,
    )
    if parsed.saved_any:
        fields.update(parsed.field_updates)
        for pkg_idx, price in parsed.package_prices.items():
            if 0 <= pkg_idx < len(packages):
                packages[pkg_idx]["amount"] = price
        draft["fields"] = fields

    draft, still_missing, _ = sync_draft_missing(draft)
    if still_missing:
        store.update_conversation(
            organizer_id,
            step="draft_missing",
            data_updates={"last_missing": still_missing},
            remove_keys=("summary_message_id", "edit_field"),
        )
        send_fn(
            organizer_id,
            chat_id,
            format_still_missing(
                still_missing,
                packages,
                errors=parsed.errors,
                saved_any=parsed.saved_any,
            ),
            buttons.back_to_menu_keyboard(),
        )
        return

    if parsed.errors:
        # All required fields existed, yet this message carried an invalid edit/extra value.
        show_summary(organizer_id, chat_id, draft, conversation, send_fn)
        return

    show_summary(organizer_id, chat_id, draft, conversation, send_fn)


def handle_edit_button(
    organizer_id: str,
    chat_id: int,
    draft_id: str,
    message_id: int | None,
    conversation: dict[str, Any],
    send_fn: SendFn,
) -> None:
    data = conversation.get("data") if isinstance(conversation.get("data"), dict) else {}
    newest_id = data.get("summary_message_id")
    open_draft = store.get_open_draft(organizer_id)

    if isinstance(message_id, int):
        try:
            telegram.remove_buttons(chat_id, message_id)
        except TelegramError:
            pass

    if not open_draft or open_draft["id"] != draft_id:
        return
    if newest_id is None or message_id != newest_id:
        return

    fields = normalize_fields(open_draft.get("fields"))
    packages = fields.get("packages") or []
    store.update_conversation(
        organizer_id,
        step="draft_edit_pick",
        remove_keys=("summary_message_id", "last_missing", "edit_field"),
    )
    send_fn(
        organizer_id,
        chat_id,
        messages.EDIT_WHICH,
        buttons.edit_fields_keyboard(packages),
    )


def handle_edit_field_choice(
    organizer_id: str,
    chat_id: int,
    field_key: str,
    message_id: int | None,
    send_fn: SendFn,
) -> None:
    if isinstance(message_id, int):
        try:
            telegram.remove_buttons(chat_id, message_id)
        except TelegramError:
            pass

    open_draft = store.get_open_draft(organizer_id)
    if not open_draft:
        return

    fields = normalize_fields(open_draft.get("fields"))
    packages = fields.get("packages") or []

    valid_fields = {"name", "event_type", "city", "event_date", "venue", "people"}
    if not packages:
        valid_fields.add("support")

    if field_key.startswith("package_price:"):
        try:
            idx = int(field_key.split(":", 1)[1])
        except ValueError:
            return
        if not (0 <= idx < len(packages)):
            return
    elif field_key not in valid_fields:
        return

    store.update_conversation(
        organizer_id,
        step="draft_edit",
        data_updates={"edit_field": field_key},
        remove_keys=("summary_message_id",),
    )
    send_fn(
        organizer_id,
        chat_id,
        edit_item_prompt(field_key, packages),
        buttons.back_to_menu_keyboard(),
    )


def handle_edit_back(
    organizer_id: str,
    chat_id: int,
    message_id: int | None,
    conversation: dict[str, Any],
    send_fn: SendFn,
) -> None:
    if isinstance(message_id, int):
        try:
            telegram.remove_buttons(chat_id, message_id)
        except TelegramError:
            pass
    open_draft = store.get_open_draft(organizer_id)
    if not open_draft:
        return
    open_draft, missing, _ = sync_draft_missing(open_draft)
    if missing:
        show_initial_missing_or_summary(organizer_id, chat_id, open_draft, conversation, send_fn)
        return
    show_summary(organizer_id, chat_id, open_draft, conversation, send_fn)


def handle_confirm_button(
    organizer_id: str,
    chat_id: int,
    draft_id: str,
    message_id: int | None,
    conversation: dict[str, Any],
    send_fn: SendFn,
) -> None:
    data = conversation.get("data") if isinstance(conversation.get("data"), dict) else {}
    newest_id = data.get("summary_message_id")
    open_draft = store.get_open_draft(organizer_id)

    # Stale summary message or already confirmed draft: clean up old buttons and send nothing.
    if not open_draft or open_draft["id"] != draft_id:
        if isinstance(message_id, int):
            try:
                telegram.remove_buttons(chat_id, message_id)
            except TelegramError:
                pass
        return

    if newest_id is None or message_id != newest_id:
        if isinstance(message_id, int):
            try:
                telegram.remove_buttons(chat_id, message_id)
            except TelegramError:
                pass
        return

    fields = normalize_fields(open_draft.get("fields"))
    packages = fields.get("packages") or []
    event_name = str(fields.get("name") or "").strip()

    try:
        supabase.confirm_draft(draft_id, chat_id)
    except supabase.RuleError as err:
        reason = str(err)
        if isinstance(message_id, int):
            try:
                telegram.remove_buttons(chat_id, message_id)
            except TelegramError:
                pass

        if reason in ("already_changed", "not_found"):
            return

        if reason == "date_has_passed":
            fields["event_date"] = None
            open_draft["fields"] = fields
            open_draft, missing, _ = sync_draft_missing(open_draft)
            if "event_date" not in missing:
                missing.insert(0, "event_date")
                store.update_draft(draft_id, open_draft["fields"], missing)
            store.update_conversation(
                organizer_id,
                step="draft_missing",
                data_updates={"last_missing": missing},
                remove_keys=("summary_message_id", "edit_field"),
            )
            send_fn(
                organizer_id,
                chat_id,
                format_still_missing(missing, packages, errors=[messages.WRONG_DATE]),
                buttons.back_to_menu_keyboard(),
            )
            return

        if reason == "details_missing":
            open_draft, missing, had_past_date = sync_draft_missing(open_draft)
            store.update_conversation(
                organizer_id,
                step="draft_missing",
                data_updates={"last_missing": missing},
                remove_keys=("summary_message_id", "edit_field"),
            )
            send_fn(
                organizer_id,
                chat_id,
                format_initial_missing(missing, packages, had_past_date=had_past_date),
                buttons.back_to_menu_keyboard(),
            )
            return
        return
    except Exception:
        # Unexpected error: keep the draft and summary buttons so the organizer can try again.
        logger.warning("Unexpected error while confirming draft")
        return

    # Remove buttons and send RECEIVED only after confirm_draft succeeds.
    if isinstance(message_id, int):
        try:
            telegram.remove_buttons(chat_id, message_id)
        except TelegramError:
            pass

    store.update_conversation(
        organizer_id,
        step="menu",
        remove_keys=DRAFT_DATA_KEYS,
    )
    # TODO FS3 1.5: tell_event for 'submitted' must not send RECEIVED again.
    next_prompt = queue_flow.next_queue_prompt(organizer_id)
    if next_prompt is not None:
        next_file, count = next_prompt
        markup = buttons.next_file_keyboard(str(next_file.get("file_name") or "proposal.pdf"), count)
    else:
        markup = buttons.back_to_menu_keyboard()
    send_fn(
        organizer_id,
        chat_id,
        messages.RECEIVED.format(event=event_name),
        markup,
    )
