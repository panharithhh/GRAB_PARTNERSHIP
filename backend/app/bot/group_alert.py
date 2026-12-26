"""Send plain-text alerts to the staff Telegram group. Owner: FS3.

No buttons, phone, score, budget or advice. Not saved in messages.
"""
from app.bot import messages, store
from app.config import settings
from app.services import telegram


def send_event_alert(template: str, request_id: str) -> None:
    """Format and send one plain-text staff group alert, respecting settings."""
    cfg = settings()
    if cfg.telegram_staff_group_id == 0:
        return
    if not store.get_delivery_settings()["group_alerts"]:
        return

    request = store.get_request_by_id(request_id)
    if not request:
        return

    url = f"{cfg.frontend_url.rstrip('/')}/requests/{request_id}"
    text = template.format(
        event=request["name"],
        contact_name=request["contact_name"],
        organization=request["org_name"],
        url=url,
    )
    # Let TelegramError propagate so jobs.py retries.
    telegram.send_message(cfg.telegram_staff_group_id, text)


def group_alert(request_id: str) -> None:
    """Alert the staff group about a newly scored proposal request."""
    send_event_alert(messages.GROUP_NEW, request_id)


def send_question_alert(contact_name: str | None, org_name: str | None) -> None:
    """Alert the staff group about a new question waiting in the chat."""
    cfg = settings()
    if cfg.telegram_staff_group_id == 0:
        return
    if not store.get_delivery_settings()["group_alerts"]:
        return

    url = f"{cfg.frontend_url.rstrip('/')}/chat"
    text = messages.GROUP_QUESTION.format(
        name=contact_name or "Organizer",
        organization=org_name or "",
        url=url,
    )
    telegram.send_message(cfg.telegram_staff_group_id, text)
