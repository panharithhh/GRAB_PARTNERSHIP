"""Runs the waiting jobs in processing_jobs. 3 tries, then "failed". Owner: FS1

Only kinds listed in HANDLERS are taken. The others stay waiting until their owner adds a handler:
advice (AI2), tell_event and group_alert (FS3 task 1.5), read_proposal (until AI1 builds it).
"""
import logging
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from app.ai import read_proposal
from app.bot import after_read, buttons, group_alert, tell_event
from app.models.proposal import ProposalRead
from app.services import scoring, supabase, telegram

log = logging.getLogger(__name__)
CAMBODIA = ZoneInfo("Asia/Phnom_Penh")
MAX_TRIES = 3
PER_RUN = 10
STUCK_AFTER = timedelta(minutes=10)
BOT_SENDS_FIRST = timedelta(minutes=2)  # longer than the slowest send with its retries


class NotYet(Exception):
    """Not an error: run this job later."""

    def __init__(self, when: datetime):
        super().__init__()
        self.when = when


def score_request(data: dict) -> None:
    request = supabase.get_request(data["request_id"])
    if not request:
        return
    if request["score"] is None:
        read = ProposalRead.model_validate(supabase.get_file(request["file_id"])["ai_result"])
        rules = supabase.newest_rules()
        points = scoring.points(read.score_facts)
        sent = datetime.fromisoformat(request["submitted_at"]).astimezone(CAMBODIA).date()
        checks = scoring.rule_checks(
            sent=sent, event_date=date.fromisoformat(request["event_date"]), city=request["city"],
            event_type=request["event_type"], **{k: rules[k] for k in ("min_weeks", "cities", "event_types")})
        supabase.save_score(request["id"], {"score": scoring.score(points, rules), "score_parts": scoring.weighted(points, rules),
                                            "rule_checks": checks, "rules_version": rules["version"]})
    # two separate jobs, so the alert goes out even if the advice fails
    for kind in ("advice", "group_alert"):
        supabase.add_job(kind, f"{kind}:{request['id']}", {"request_id": request["id"]})


def send_message(data: dict) -> None:
    message = supabase.get_message(data["message_id"])
    if not message:
        return
    if message["delivery"] == "waiting":
        # The bot sends its own replies right after saving them. Only step in if it clearly did not.
        if message["sender"] == "bot":
            when = datetime.fromisoformat(message["created_at"]) + BOT_SENDS_FIRST
            if when > datetime.now(timezone.utc):
                raise NotYet(when)
        chat_id = supabase.chat_id_of(message["organizer_id"])
        if message["sender"] == "bot" and message["offer_id"]:
            tg_id = telegram.send_buttons(chat_id, message["body"], buttons.offer_keyboard(message["offer_id"]))
        else:
            tg_id = telegram.send_message(chat_id, message["body"])
        supabase.set_delivery(message["id"], "sent", tg_id)
    elif message["delivery"] != "sent":
        return
    # Also on a second try after the send worked. The database sets the date only once.
    if message["offer_id"]:
        supabase.offer_delivered(message["offer_id"])


HANDLERS = {
    "score_request": score_request,
    "send_message": send_message,
    "tell_event": lambda data: tell_event.tell_event(data["event_id"]),
    "group_alert": lambda data: group_alert.group_alert(data["request_id"]),
}
if hasattr(read_proposal, "read_proposal"):  # AI1: def read_proposal(file_id), then this starts to run
    HANDLERS["read_proposal"] = lambda data: read_proposal.read_proposal(data["file_id"])


def _gave_up(job: dict) -> None:
    if job["kind"] == "send_message":
        message = supabase.get_message(job["input"]["message_id"])
        if message and message["delivery"] == "waiting":  # never call a sent message failed
            supabase.set_delivery(message["id"], "failed")
    elif job["kind"] == "read_proposal":
        try:
            after_read.fail_and_notify(job["input"]["file_id"])
        except Exception as error:
            log.warning("after_read on gave_up failed: %s", type(error).__name__)


def _failed(job: dict, tries: int, error: str) -> None:
    if tries < MAX_TRIES:
        later = datetime.now(timezone.utc) + timedelta(minutes=tries)
        supabase.retry_job(job["id"], error, later.isoformat())
    else:
        supabase.fail_job(job["id"], error)
        _gave_up(job)


def run() -> int:
    """Returns how many jobs were done."""
    for job in supabase.stuck_jobs((datetime.now(timezone.utc) - STUCK_AFTER).isoformat()):
        _failed(job, job["tries"], "stopped in the middle")
    done = 0
    for job in supabase.due_jobs(list(HANDLERS), PER_RUN):
        if not supabase.claim_job(job):
            continue
        try:
            HANDLERS[job["kind"]](job["input"])
        except NotYet as later:
            supabase.postpone_job(job["id"], job["tries"], later.when.isoformat())
        except Exception as error:
            # only the type: the text of an error can hold personal data or a key
            log.warning("job %s (%s) failed: %s", job["id"], job["kind"], type(error).__name__)
            _failed(job, job["tries"] + 1, type(error).__name__)
        else:
            supabase.finish_job(job["id"])
            done += 1
    return done
