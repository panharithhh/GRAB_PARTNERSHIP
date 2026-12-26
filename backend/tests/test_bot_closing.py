from copy import deepcopy
from datetime import datetime, timedelta, timezone
import logging
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.bot import buttons, handlers, messages, reminders as bot_reminders, store, tell_event
from app.config import settings
from app.services import reminders as timer, supabase, telegram
from app.services.supabase import RuleError
from app.services.telegram import TelegramError
from tests.fakedb import get_table_schema, parse_select_columns, project_row, validate_column, validate_write_row

NOW = datetime(2026, 12, 26, 10, 0, tzinfo=timezone.utc)


def _json_path_get(row: dict, column: str):
    if "->>" in column:
        col, key = column.split("->>", 1)
        obj = row.get(col)
        return obj.get(key) if isinstance(obj, dict) else None
    return row.get(column)


class FakeQuery:
    def __init__(self, fake_db: "FakeDB", table: str) -> None:
        get_table_schema(table)
        self.db = fake_db
        self.table = table
        self._op = "select"
        self._selected_cols: list[str] | None = None
        self._payload = None
        self._on_conflict = ""
        self._ignore_duplicates = False
        self._filters: list[tuple[str, str, object]] = []
        self._sort: list[tuple[str, bool]] = []
        self._limit: int | None = None

    def select(self, columns: str = "*") -> "FakeQuery":
        self._op = "select"
        self._selected_cols = parse_select_columns(self.table, columns)
        return self

    def insert(self, payload: dict) -> "FakeQuery":
        self._op = "insert"
        self._payload = deepcopy(payload)
        return self

    def update(self, payload: dict) -> "FakeQuery":
        self._op = "update"
        self._payload = deepcopy(payload)
        return self

    def upsert(self, payload: dict, on_conflict: str = "", ignore_duplicates: bool = False) -> "FakeQuery":
        validate_column(self.table, on_conflict)
        self._op = "upsert"
        self._payload = deepcopy(payload)
        self._on_conflict = on_conflict
        self._ignore_duplicates = ignore_duplicates
        return self

    def eq(self, column: str, value: object) -> "FakeQuery":
        validate_column(self.table, column)
        self._filters.append((column, "eq", value))
        return self

    def in_(self, column: str, values) -> "FakeQuery":
        validate_column(self.table, column)
        self._filters.append((column, "in", set(values)))
        return self

    def filter(self, column: str, operator: str, value: object) -> "FakeQuery":
        validate_column(self.table, column)
        self._filters.append((column, operator, value))
        return self

    def gte(self, column: str, value: object) -> "FakeQuery":
        validate_column(self.table, column)
        self._filters.append((column, "gte", value))
        return self

    def lt(self, column: str, value: object) -> "FakeQuery":
        validate_column(self.table, column)
        self._filters.append((column, "lt", value))
        return self

    def is_(self, column: str, _value: object) -> "FakeQuery":
        validate_column(self.table, column)
        self._filters.append((column, "is", "null"))
        return self

    def order(self, column: str, desc: bool = False) -> "FakeQuery":
        validate_column(self.table, column)
        self._sort.append((column, desc))
        return self

    def limit(self, count: int) -> "FakeQuery":
        self._limit = count
        return self

    def _matches(self, row: dict) -> bool:
        for col, op, expected in self._filters:
            actual = _json_path_get(row, col)
            if op == "eq" and actual != expected:
                return False
            if op == "in" and actual not in expected:
                return False
            if op == "is" and expected == "null" and actual is not None:
                return False
            if op == "gte" and (actual is None or str(actual) < str(expected)):
                return False
            if op == "lt" and (actual is None or str(actual) >= str(expected)):
                return False
        return True

    def execute(self) -> SimpleNamespace:
        if self.db.fail_table == self.table and self._op in self.db.fail_ops:
            raise RuntimeError(f"db fail on {self.table}")
        rows = self.db.tables.setdefault(self.table, [])
        if self._op == "select":
            found = [r for r in rows if self._matches(r)]
            for col, desc in reversed(self._sort):
                found = sorted(found, key=lambda r: r.get(col) if r.get(col) is not None else "", reverse=desc)
            if self._limit is not None:
                found = found[: self._limit]
            return SimpleNamespace(data=[project_row(r, self._selected_cols) for r in found])

        if self._op == "insert":
            validate_write_row(self.table, self._payload, is_insert=True)
            row = deepcopy(self._payload)
            if self.table == "messages":
                self.db.next_id += 1
                row["id"] = self.db.next_id
                row.setdefault("delivery", "sent")
                row.setdefault("tg_message_id", None)
                row.setdefault("needs_reply", False)
                row.setdefault("handled_at", None)
                row.setdefault("offer_id", None)
                row.setdefault("request_id", None)
                row.setdefault("created_at", NOW.isoformat())
            rows.append(row)
            return SimpleNamespace(data=[deepcopy(row)])

        if self._op == "update":
            validate_write_row(self.table, self._payload, is_insert=False)
            updated = []
            for row in rows:
                if self._matches(row):
                    row.update(deepcopy(self._payload))
                    updated.append(deepcopy(row))
            return SimpleNamespace(data=updated)

        if self._op == "upsert":
            validate_write_row(self.table, self._payload, is_insert=True)
            key = self._on_conflict
            existing = next((r for r in rows if r.get(key) == self._payload.get(key)), None)
            if existing is not None:
                if self._ignore_duplicates:
                    return SimpleNamespace(data=[])
                existing.update(deepcopy(self._payload))
                return SimpleNamespace(data=[deepcopy(existing)])
            row = deepcopy(self._payload)
            if self.table == "organizers":
                row.setdefault("id", str(uuid4()))
            elif self.table == "conversations":
                row.setdefault("step", "menu")
                row.setdefault("data", {})
                row.setdefault("quiet_until", None)
                row.setdefault("busy_told_at", None)
            rows.append(row)
            return SimpleNamespace(data=[deepcopy(row)])

        raise AssertionError(f"Unsupported op {self._op}")


class FakeDB:
    def __init__(self) -> None:
        self.next_id = 0
        self.fail_table: str | None = None
        self.fail_ops: set[str] = set()
        self.tables: dict[str, list[dict]] = {
            "organizers": [
                {"id": "org-1", "tg_chat_id": 111, "contact_name": "Sophea", "org_name": "Night Org", "phone": "012345678"},
                {"id": "org-2", "tg_chat_id": 222, "contact_name": "Dara", "org_name": "Other Org", "phone": "098765432"},
            ],
            "conversations": [
                {"organizer_id": "org-1", "step": "menu", "data": {}, "quiet_until": None, "busy_told_at": None},
                {"organizer_id": "org-2", "step": "menu", "data": {}, "quiet_until": None, "busy_told_at": None},
            ],
            "requests": [
                {
                    "id": "req-1",
                    "code": "EP-001",
                    "organizer_id": "org-1",
                    "name": "Night Run",
                    "contact_name": "Sophea",
                    "org_name": "Night Org",
                    "phone": "012345678",
                    "status": "expired",
                    "status_at": (NOW - timedelta(days=5)).isoformat(),
                    "submitted_at": (NOW - timedelta(days=10)).isoformat(),
                    "score": 80,
                    "staff_reminded_at": None,
                    "support_note": "",
                    "agreed_includes": "",
                    "end_reason": None,
                }
            ],
            "offers": [],
            "info_requests": [],
            "request_events": [],
            "messages": [],
            "drafts": [],
            "proposal_files": [],
            "processing_jobs": [],
            "rules_versions": [{"version": 1, "low_score_below": 60}],
            "settings": [{"id": 1, "contact_days": 3, "group_alerts": True, "max_proposals_per_day": 3, "max_wrong_files_per_day": 3}],
        }

    def table(self, name: str) -> FakeQuery:
        return FakeQuery(self, name)


class FakeTelegram:
    def __init__(self) -> None:
        self.next_msg_id = 500
        self.sent: list[dict] = []
        self.removed: list[tuple[int, int]] = []
        self.fail_group = False

    def send_message(self, chat_id: int, text: str) -> int:
        if self.fail_group and chat_id < 0:
            raise TelegramError("group down")
        self.next_msg_id += 1
        self.sent.append({"chat_id": chat_id, "text": text, "buttons": None, "msg_id": self.next_msg_id})
        return self.next_msg_id

    def send_buttons(self, chat_id: int, text: str, markup) -> int:
        self.next_msg_id += 1
        self.sent.append({"chat_id": chat_id, "text": text, "buttons": markup, "msg_id": self.next_msg_id})
        return self.next_msg_id

    def remove_buttons(self, chat_id: int, message_id: int) -> None:
        self.removed.append((chat_id, message_id))

    def answer_callback(self, _cb_id: str) -> None:
        return None


@pytest.fixture
def env(monkeypatch):
    db = FakeDB()
    tg = FakeTelegram()
    monkeypatch.setattr(supabase, "db", lambda: db)
    monkeypatch.setattr(store, "db", lambda: db)
    monkeypatch.setattr(telegram, "send_message", tg.send_message)
    monkeypatch.setattr(telegram, "send_buttons", tg.send_buttons)
    monkeypatch.setattr(telegram, "remove_buttons", tg.remove_buttons)
    monkeypatch.setattr(telegram, "answer_callback", tg.answer_callback)
    monkeypatch.setattr(settings(), "telegram_staff_group_id", -999)
    monkeypatch.setattr(settings(), "frontend_url", "https://portal.example")
    return db, tg


def _labels(markup) -> list[str]:
    return [btn["text"] for row in (markup or []) for btn in row]


def _cb(chat_id: int, data: str, *, msg_id: int = 700, cb_id: str = "cb1") -> dict:
    return {
        "callback_query": {
            "id": cb_id,
            "data": data,
            "message": {"message_id": msg_id, "chat": {"id": chat_id, "type": "private"}},
        }
    }


def test_offer_ended_sends_once_removes_all_offer_buttons_and_stops_counter(env):
    db, tg = env
    db.tables["offers"].append(
        {"id": "off-1", "request_id": "req-1", "amount": 4000, "includes": "Booth", "status": "ended", "ends_at": NOW.isoformat()}
    )
    # Original offer message + reminder offer message
    db.tables["messages"].extend(
        [
            {"id": 1, "organizer_id": "org-1", "request_id": "req-1", "offer_id": "off-1", "sender": "bot", "kind": "message", "body": "Offer", "tg_message_id": 101, "delivery": "sent"},
            {"id": 2, "organizer_id": "org-1", "request_id": "req-1", "offer_id": "off-1", "sender": "bot", "kind": "message", "body": "Reminder", "tg_message_id": 102, "delivery": "sent"},
        ]
    )
    db.next_id = 10
    db.tables["conversations"][0].update(
        step="counter",
        data={"counter": {"offer_id": "off-1", "check_message_id": 103}},
    )
    db.tables["drafts"].append({"id": "d-1", "organizer_id": "org-1", "status": "open", "fields": {"name": "Other"}})
    db.tables["request_events"].append(
        {"id": 10, "request_id": "req-1", "kind": "offer_ended", "offer_id": "off-1", "created_at": NOW.isoformat()}
    )

    # First run: organizer gets OFFER_ENDED, group alert fails -> retry must not resend to organizer.
    tg.fail_group = True
    with pytest.raises(TelegramError):
        tell_event.tell_event(10)

    org_msgs = [m for m in tg.sent if m["chat_id"] == 111]
    assert len(org_msgs) == 1
    assert org_msgs[0]["text"] == messages.OFFER_ENDED.format(event="Night Run")
    assert _labels(org_msgs[0]["buttons"]) == [buttons.LABEL_STILL_INTERESTED, buttons.LABEL_BACK_TO_MENU]
    assert {101, 102, 103}.issubset({mid for _cid, mid in tg.removed})
    assert db.tables["conversations"][0]["step"] == "menu"
    assert "counter" not in db.tables["conversations"][0]["data"]
    assert db.tables["drafts"][0]["status"] == "open"

    # Retry succeeds for group alert without sending to organizer again.
    tg.fail_group = False
    tell_event.tell_event(10)
    assert len([m for m in tg.sent if m["chat_id"] == 111]) == 1
    group_msgs = [m for m in tg.sent if m["chat_id"] == -999]
    assert len(group_msgs) == 1
    assert group_msgs[0]["text"] == messages.GROUP_OFFER_ENDED.format(
        event="Night Run", url="https://portal.example/requests/req-1"
    )


def test_closed_notes_remove_all_offer_and_info_buttons_and_reject_unknown_note(env):
    db, tg = env
    db.tables["offers"].append(
        {"id": "off-1", "request_id": "req-1", "amount": 4000, "includes": "Booth", "status": "ended", "ends_at": NOW.isoformat()}
    )
    db.tables["info_requests"].append(
        {"id": 5, "request_id": "req-1", "question": "How many guests?", "asked_at": NOW.isoformat(), "answered_at": None}
    )
    db.tables["messages"].extend(
        [
            {"id": 1, "organizer_id": "org-1", "request_id": "req-1", "offer_id": "off-1", "sender": "bot", "kind": "message", "body": "Offer", "tg_message_id": 201, "delivery": "sent"},
            {"id": 2, "organizer_id": "org-1", "request_id": "req-1", "offer_id": "off-1", "sender": "bot", "kind": "message", "body": "Rem", "tg_message_id": 202, "delivery": "sent"},
            {"id": 3, "organizer_id": "org-1", "request_id": "req-1", "offer_id": None, "sender": "bot", "kind": "message", "body": messages.ASK_INFO.format(event="Night Run", question="How many guests?"), "tg_message_id": 203, "delivery": "sent"},
            {"id": 4, "organizer_id": "org-1", "request_id": "req-1", "offer_id": None, "sender": "bot", "kind": "message", "body": f"{messages.ASK_INFO_REMINDER.format(event='Night Run')}\n\nHow many guests?", "tg_message_id": 204, "delivery": "sent"},
        ]
    )
    db.next_id = 10
    db.tables["conversations"][0].update(
        step="answer",
        data={"answer": {"info_id": 5, "question_message_id": 203}},
    )
    db.tables["request_events"].extend(
        [
            {"id": 20, "request_id": "req-1", "kind": "closed", "note": "The event date has passed", "created_at": NOW.isoformat()},
            {"id": 21, "request_id": "req-1", "kind": "closed", "note": "No answer to our question", "created_at": NOW.isoformat()},
            {"id": 22, "request_id": "req-1", "kind": "closed", "note": "Something weird", "created_at": NOW.isoformat()},
        ]
    )

    tell_event.tell_event(20)
    assert tg.sent[-2]["text"] == messages.DATE_PASSED.format(event="Night Run")
    assert tg.sent[-1]["text"] == messages.GROUP_CLOSED.format(
        event="Night Run", url="https://portal.example/requests/req-1"
    )
    assert {201, 202, 203, 204}.issubset({mid for _cid, mid in tg.removed})
    assert db.tables["conversations"][0]["step"] == "menu"
    assert "answer" not in db.tables["conversations"][0]["data"]

    tell_event.tell_event(21)
    assert tg.sent[-2]["text"] == messages.ASK_INFO_CLOSED.format(event="Night Run")

    with pytest.raises(ValueError):
        tell_event.tell_event(22)


def test_still_interested_event_is_group_only(env):
    db, tg = env
    db.tables["request_events"].append(
        {"id": 30, "request_id": "req-1", "kind": "still_interested", "created_at": NOW.isoformat()}
    )

    tell_event.tell_event(30)
    assert len(tg.sent) == 1
    assert tg.sent[0]["chat_id"] == -999
    assert tg.sent[0]["text"] == messages.GROUP_STILL_INTERESTED.format(
        event="Night Run", url="https://portal.example/requests/req-1"
    )


def test_still_interested_button_double_tap_silent_changed_shows_proposals_and_unexpected_keeps_button(env, monkeypatch):
    db, tg = env
    db.tables["requests"][0]["status"] = "expired"

    # Unexpected error keeps button so they can retry.
    monkeypatch.setattr(supabase, "still_interested", lambda _r, _c: (_ for _ in ()).throw(RuntimeError("boom")))
    handlers.handle(_cb(111, f"{buttons.STILL_INTERESTED_PREFIX}req-1", msg_id=801))
    assert (111, 801) not in tg.removed

    # Success moves to in_discussion, removes button, sends TEAM_WILL_REPLY.
    def ok_still(req_id, chat_id):
        req = db.tables["requests"][0]
        if req["id"] != req_id or chat_id != 111:
            raise RuleError("not_found")
        if req["status"] != "expired":
            raise RuleError("already_changed")
        req["status"] = "in_discussion"

    monkeypatch.setattr(supabase, "still_interested", ok_still)
    handlers.handle(_cb(111, f"{buttons.STILL_INTERESTED_PREFIX}req-1", msg_id=801, cb_id="c1"))
    assert (111, 801) in tg.removed
    assert tg.sent[-1]["text"] == messages.TEAM_WILL_REPLY
    assert _labels(tg.sent[-1]["buttons"]) == [buttons.LABEL_BACK_TO_MENU]

    # Second tap while in_discussion: silent cleanup only.
    sent_before = len(tg.sent)
    handlers.handle(_cb(111, f"{buttons.STILL_INTERESTED_PREFIX}req-1", msg_id=801, cb_id="c2"))
    assert len(tg.sent) == sent_before

    # Closed status or wrong chat shows My proposals.
    db.tables["requests"][0]["status"] = "closed"
    handlers.handle(_cb(111, f"{buttons.STILL_INTERESTED_PREFIX}req-1", msg_id=802, cb_id="c3"))
    assert messages.MY_PROPOSALS in tg.sent[-1]["text"]

    handlers.handle(_cb(222, f"{buttons.STILL_INTERESTED_PREFIX}req-1", msg_id=803, cb_id="c4"))
    assert messages.NO_PROPOSALS in tg.sent[-1]["text"]


def test_accept_and_answer_remove_both_original_and_reminder_buttons(env, monkeypatch):
    db, tg = env
    db.tables["requests"][0]["status"] = "offered"
    db.tables["offers"].append(
        {"id": "off-1", "request_id": "req-1", "amount": 3000, "includes": "Booth", "status": "open", "ends_at": (NOW + timedelta(days=5)).isoformat()}
    )
    db.tables["messages"].extend(
        [
            {"id": 1, "organizer_id": "org-1", "request_id": "req-1", "offer_id": "off-1", "sender": "bot", "kind": "message", "body": "Offer", "tg_message_id": 301, "delivery": "sent"},
            {"id": 2, "organizer_id": "org-1", "request_id": "req-1", "offer_id": "off-1", "sender": "bot", "kind": "message", "body": "Reminder", "tg_message_id": 302, "delivery": "sent"},
        ]
    )
    db.next_id = 10
    monkeypatch.setattr(supabase, "accept_offer", lambda _o, _c: None)
    handlers.handle(_cb(111, f"{buttons.OFFER_ACCEPT_PREFIX}off-1", msg_id=302, cb_id="acc1"))
    assert {301, 302}.issubset({mid for _cid, mid in tg.removed})

    # Answer removes both original ASK_INFO and ASK_INFO_REMINDER buttons.
    tg.removed.clear()
    db.tables["info_requests"].append(
        {"id": 9, "request_id": "req-1", "question": "Need stage?", "asked_at": NOW.isoformat(), "answered_at": None}
    )
    db.tables["messages"].extend(
        [
            {"id": 3, "organizer_id": "org-1", "request_id": "req-1", "offer_id": None, "sender": "bot", "kind": "message", "body": messages.ASK_INFO.format(event="Night Run", question="Need stage?"), "tg_message_id": 401, "delivery": "sent"},
            {"id": 4, "organizer_id": "org-1", "request_id": "req-1", "offer_id": None, "sender": "bot", "kind": "message", "body": f"{messages.ASK_INFO_REMINDER.format(event='Night Run')}\n\nNeed stage?", "tg_message_id": 402, "delivery": "sent"},
        ]
    )
    db.tables["conversations"][0].update(step="answer", data={"answer": {"info_id": 9, "question_message_id": 402}})
    monkeypatch.setattr(supabase, "answer_info", lambda _i, _c, _t: None)
    handlers.handle({"message": {"message_id": 99, "chat": {"id": 111, "type": "private"}, "text": "Yes"}})
    assert {401, 402}.issubset({mid for _cid, mid in tg.removed})


def test_bot_reminders_functions_zero_offer_skips_and_db_errors(env):
    db, tg = env
    db.tables["offers"].extend(
        [
            {"id": "off-zero", "request_id": "req-1", "amount": 0, "includes": "promo codes", "status": "open", "ends_at": (NOW + timedelta(days=2)).isoformat()},
            {"id": "off-done", "request_id": "req-1", "amount": 100, "includes": "x", "status": "accepted", "ends_at": (NOW + timedelta(days=2)).isoformat()},
        ]
    )
    assert bot_reminders.remind_offer("off-done") is False
    assert bot_reminders.remind_offer("missing") is False
    assert bot_reminders.remind_offer("off-zero") is True
    assert "$0" not in tg.sent[-1]["text"]
    assert "promo codes" in tg.sent[-1]["text"]
    assert tg.sent[-1]["buttons"] == buttons.offer_keyboard("off-zero")

    db.tables["info_requests"].extend(
        [
            {"id": 1, "request_id": "req-1", "question": "Open Q?", "asked_at": NOW.isoformat(), "answered_at": None},
            {"id": 2, "request_id": "req-1", "question": "Done Q?", "asked_at": NOW.isoformat(), "answered_at": NOW.isoformat()},
        ]
    )
    assert bot_reminders.remind_info(2) is False
    db.tables["requests"][0]["status"] = "closed"
    assert bot_reminders.remind_info(1) is False
    db.tables["requests"][0]["status"] = "info"
    assert bot_reminders.remind_info(1) is True
    assert tg.sent[-1]["text"] == f"{messages.ASK_INFO_REMINDER.format(event='Night Run')}\n\nOpen Q?"
    assert tg.sent[-1]["buttons"] == buttons.answer_keyboard(1)

    assert bot_reminders.tell_busy("org-1") is False

    # DB errors propagate.
    db.fail_table = "offers"
    db.fail_ops = {"select"}
    with pytest.raises(RuntimeError):
        bot_reminders.remind_offer("off-zero")


def test_tell_busy_due_once_resets_after_reply_and_isolates_errors(env, monkeypatch):
    db, tg = env
    old_time = (NOW - timedelta(minutes=6)).isoformat()
    recent_time = (NOW - timedelta(minutes=2)).isoformat()
    db.tables["messages"].extend(
        [
            {"id": 1, "organizer_id": "org-1", "sender": "organizer", "kind": "message", "body": "Help?", "needs_reply": True, "handled_at": None, "created_at": old_time},
            {"id": 2, "organizer_id": "org-2", "sender": "organizer", "kind": "message", "body": "Wait", "needs_reply": True, "handled_at": None, "created_at": recent_time},
        ]
    )

    assert bot_reminders.tell_busy_due(NOW) == 1
    assert tg.sent[-1]["chat_id"] == 111
    assert tg.sent[-1]["text"] == messages.TEAM_BUSY
    assert _labels(tg.sent[-1]["buttons"]) == [buttons.LABEL_ASK, buttons.LABEL_BACK_TO_MENU]
    assert db.tables["conversations"][0]["busy_told_at"] == NOW.isoformat()

    # Running again sends nothing while same message waits.
    assert bot_reminders.tell_busy_due(NOW + timedelta(minutes=1)) == 0

    # Staff reply clears old message; new question >5m later sends TEAM_BUSY again.
    db.tables["messages"][0]["needs_reply"] = False
    db.tables["messages"][0]["handled_at"] = (NOW + timedelta(minutes=2)).isoformat()
    db.tables["messages"].append(
        {"id": 3, "organizer_id": "org-1", "sender": "organizer", "kind": "message", "body": "Another?", "needs_reply": True, "handled_at": None, "created_at": (NOW + timedelta(minutes=3)).isoformat()}
    )
    assert bot_reminders.tell_busy_due(NOW + timedelta(minutes=9)) == 2

    # One organizer failing does not stop the other.
    db.tables["conversations"][0]["busy_told_at"] = None
    db.tables["conversations"][1]["busy_told_at"] = None
    calls = []
    real_tell = bot_reminders.tell_busy

    def flaky(org_id):
        calls.append(org_id)
        if org_id == "org-1":
            raise RuntimeError("boom")
        return real_tell(org_id)

    monkeypatch.setattr(bot_reminders, "tell_busy", flaky)
    assert bot_reminders.tell_busy_due(NOW + timedelta(minutes=10)) == 1
    assert set(calls) == {"org-1", "org-2"}


def test_timer_marks_reminded_on_false_and_skips_mark_on_error(env, monkeypatch, caplog):
    db, _ = env
    db.tables["requests"][0]["status"] = "info"
    db.tables["info_requests"].append(
        {"id": 1, "request_id": "req-1", "question": "Q?", "asked_at": (NOW - timedelta(days=3)).isoformat(), "answered_at": None, "reminded_at": None}
    )
    db.tables["offers"].append(
        {"id": "off-1", "request_id": "req-1", "amount": 100, "includes": "Booth", "status": "open", "delivered_at": (NOW - timedelta(days=5)).isoformat(), "ends_at": (NOW + timedelta(days=1)).isoformat(), "reminded_at": None}
    )

    # Returns False -> still marks reminded_at.
    monkeypatch.setattr(bot_reminders, "remind_info", lambda _id: False)
    monkeypatch.setattr(bot_reminders, "remind_offer", lambda _id: False)
    timer.run(NOW)
    assert db.tables["info_requests"][0]["reminded_at"] == NOW.isoformat()
    assert db.tables["offers"][0]["reminded_at"] == NOW.isoformat()

    # Raises -> does NOT mark reminded_at.
    db.tables["info_requests"][0]["reminded_at"] = None
    monkeypatch.setattr(bot_reminders, "remind_info", lambda _id: (_ for _ in ()).throw(RuntimeError("fail")))
    caplog.set_level(logging.WARNING)
    timer.run(NOW)
    assert db.tables["info_requests"][0]["reminded_at"] is None
    assert "Sophea" not in caplog.text
    assert "012345678" not in caplog.text


def test_two_open_questions_answer_one_keeps_other_button_and_it_can_be_answered(env, monkeypatch):
    db, tg = env
    db.tables["requests"][0]["status"] = "info"
    db.tables["info_requests"].extend(
        [
            {"id": 11, "request_id": "req-1", "question": "Need stage?", "asked_at": NOW.isoformat(), "answered_at": None},
            # Question B contains question A's text, so a loose match would wrongly hit it.
            {"id": 12, "request_id": "req-1", "question": "Need stage?\n\nAnd lights?", "asked_at": NOW.isoformat(), "answered_at": None},
        ]
    )
    ask = lambda q: messages.ASK_INFO.format(event="Night Run", question=q)  # noqa: E731
    rem = lambda q: f"{messages.ASK_INFO_REMINDER.format(event='Night Run')}\n\n{q}"  # noqa: E731
    base = {"organizer_id": "org-1", "request_id": "req-1", "offer_id": None, "sender": "bot", "kind": "message", "delivery": "sent"}
    db.tables["messages"].extend(
        [
            {**base, "id": 1, "body": ask("Need stage?"), "tg_message_id": 601},
            {**base, "id": 2, "body": rem("Need stage?"), "tg_message_id": 602},
            {**base, "id": 3, "body": ask("Need stage?\n\nAnd lights?"), "tg_message_id": 603},
            {**base, "id": 4, "body": rem("Need stage?\n\nAnd lights?"), "tg_message_id": 604},
        ]
    )
    db.next_id = 10
    answered: list[int] = []

    def fake_answer(info_id, chat_id, text):
        answered.append(info_id)
        next(i for i in db.tables["info_requests"] if i["id"] == info_id)["answered_at"] = NOW.isoformat()

    monkeypatch.setattr(supabase, "answer_info", fake_answer)

    handlers.handle(_cb(111, f"{buttons.INFO_ANSWER_PREFIX}11", msg_id=602, cb_id="a1"))
    handlers.handle({"message": {"message_id": 90, "chat": {"id": 111, "type": "private"}, "text": "Yes"}})
    removed = {mid for _cid, mid in tg.removed}
    assert {601, 602} <= removed
    assert not ({603, 604} & removed)

    # The other question still works.
    handlers.handle(_cb(111, f"{buttons.INFO_ANSWER_PREFIX}12", msg_id=603, cb_id="a2"))
    assert tg.sent[-1]["text"] == messages.ANSWER_ASK
    handlers.handle({"message": {"message_id": 91, "chat": {"id": 111, "type": "private"}, "text": "Yes, both"}})
    assert answered == [11, 12]
    assert {603, 604} <= {mid for _cid, mid in tg.removed}


@pytest.mark.parametrize("kind", ["counter_offer", "info_answer", "still_interested", "budget_problem"])
def test_non_chat_waiting_messages_never_send_team_busy(env, kind):
    db, tg = env
    db.tables["messages"].append(
        {"id": 1, "organizer_id": "org-1", "sender": "organizer", "kind": kind, "body": "x", "needs_reply": True,
         "handled_at": None, "created_at": (NOW - timedelta(minutes=10)).isoformat()}
    )
    assert bot_reminders.tell_busy_due(NOW) == 0
    assert bot_reminders.tell_busy("org-1") is False
    assert tg.sent == []
    assert db.tables["conversations"][0]["busy_told_at"] is None


@pytest.mark.parametrize("kind", ["message", "typed_offer"])
def test_chat_message_and_typed_offer_send_team_busy_once(env, kind):
    db, tg = env
    db.tables["messages"].append(
        {"id": 1, "organizer_id": "org-1", "sender": "organizer", "kind": kind, "body": "x", "needs_reply": True,
         "handled_at": None, "created_at": (NOW - timedelta(minutes=6)).isoformat()}
    )
    assert bot_reminders.tell_busy_due(NOW) == 1
    assert bot_reminders.tell_busy_due(NOW + timedelta(minutes=1)) == 0
    assert [m["text"] for m in tg.sent] == [messages.TEAM_BUSY]
