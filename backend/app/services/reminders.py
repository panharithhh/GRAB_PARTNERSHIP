"""Reminders for requests that wait too long, see docs/PRD.md. Each one once. Owner: FS1 and FS3

Closing is done by close_due() in the database. Telling the organizer about it is FS3's tell_event job.
"""
import logging
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from app.bot import messages
from app.config import settings
from app.services import supabase, telegram
from app.services.views import money

log = logging.getLogger(__name__)
CAMBODIA = ZoneInfo("Asia/Phnom_Penh")
OFFER_REMINDER_BEFORE = timedelta(days=2)


def working_days(since: datetime, now: datetime) -> int:
    """Monday to Friday, Cambodia time. Public holidays are not counted out."""
    day, end, count = since.astimezone(CAMBODIA).date(), now.astimezone(CAMBODIA).date(), 0
    while day < end:
        day += timedelta(days=1)
        count += day.weekday() < 5
    return count


def _staff(now: datetime) -> None:
    group = settings().telegram_staff_group_id
    if not group or not supabase.get_settings()["group_alerts"]:
        return  # not marked, so it is sent once the group is set up
    low = supabase.newest_rules()["low_score_below"]
    for r in supabase.requests_waiting():
        since = datetime.fromisoformat(r["status_at"])
        if r["staff_reminded_at"] and datetime.fromisoformat(r["staff_reminded_at"]) >= since:
            continue
        if r["status"] == "submitted" and r["score"] is not None and r["score"] < low:
            due, why = now - since >= timedelta(days=7), "has waited 7 days for review (low score)"
        else:
            what = "review" if r["status"] == "submitted" else "an answer to their reply"
            due, why = working_days(since, now) >= 3, f"has waited 3 working days for {what}"
        if due:
            telegram.send_message(group, f"Reminder: {r['code']} {r['name']} {why}.")
            supabase.mark_reminded("requests", "staff_reminded_at", r["id"], now.isoformat())


def _organizers(now: datetime) -> None:
    for q in supabase.questions_to_remind((now - timedelta(days=2)).isoformat()):
        r = supabase.get_request(q["request_id"])
        if r and r["status"] == "info":
            supabase.add_bot_message(r["organizer_id"], r["id"], messages.ASK_INFO_REMINDER.format(event=r["name"]))
            supabase.mark_reminded("info_requests", "reminded_at", q["id"], now.isoformat())
    for o in supabase.offers_to_remind((now + OFFER_REMINDER_BEFORE).isoformat()):
        ends = datetime.fromisoformat(o["ends_at"])
        r = supabase.get_request(o["request_id"])
        if r and ends > now:
            day = ends.astimezone(CAMBODIA)
            text = messages.OFFER_REMINDER.format(amount=f"${money(o['amount']):,}", event=r["name"], date=f"{day.day} {day:%b}")
            supabase.add_bot_message(r["organizer_id"], r["id"], text)
            supabase.mark_reminded("offers", "reminded_at", o["id"], now.isoformat())


def run(now: datetime | None = None) -> None:
    now = now or datetime.now(timezone.utc)
    for part in (_staff, _organizers):
        try:
            part(now)
        except Exception as error:  # one failing reminder must not stop closing or the jobs
            log.warning("reminders failed: %s", type(error).__name__)
