from copy import deepcopy
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from app.ai import match_question as match_question_mod
from app.bot import buttons, handlers, messages, parse_answers, store
from app.config import settings
from app.services import supabase, telegram
from tests.fakedb import get_table_schema, parse_select_columns, project_row, validate_column, validate_write_row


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

    def gte(self, column: str, value: object) -> "FakeQuery":
        validate_column(self.table, column)
        self._filters.append((column, "gte", value))
        return self

    def is_(self, column: str, _value: object) -> "FakeQuery":
        validate_column(self.table, column)
        self._filters.append((column, "is", "null"))
        return self

    def filter(self, column: str, operator: str, value: object) -> "FakeQuery":
        validate_column(self.table, column)
        self._filters.append((column, operator, value))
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
        return True

    def execute(self) -> SimpleNamespace:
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
            if self.table in ("messages", "bot_questions"):
                self.db.next_id += 1
                row["id"] = self.db.next_id
            if self.table == "messages":
                row.setdefault("delivery", "sent")
                row.setdefault("tg_message_id", None)
                row.setdefault("request_id", None)
                row.setdefault("needs_reply", False)
                row.setdefault("handled_at", None)
                row.setdefault("created_at", datetime.now(timezone.utc).isoformat())
            elif self.table == "bot_questions":
                row.setdefault("answer_ids", [])
                row.setdefault("sent_to_staff", False)
                row.setdefault("created_at", datetime.now(timezone.utc).isoformat())
            rows.append(row)
            return SimpleNamespace(data=[project_row(row, self._selected_cols)])

        if self._op == "update":
            validate_write_row(self.table, self._payload, is_insert=False)
            updated = []
            for row in rows:
                if self._matches(row):
                    row.update(deepcopy(self._payload))
                    updated.append(project_row(row, self._selected_cols))
            return SimpleNamespace(data=updated)

        if self._op == "upsert":
            existing = next(
                (r for r in rows if r.get(self._on_conflict) == self._payload.get(self._on_conflict)),
                None,
            )
            if existing is not None:
                if self._ignore_duplicates:
                    return SimpleNamespace(data=[])
                validate_write_row(self.table, self._payload, is_insert=False)
                existing.update(deepcopy(self._payload))
                return SimpleNamespace(data=[project_row(existing, self._selected_cols)])
            validate_write_row(self.table, self._payload, is_insert=True)
            row = deepcopy(self._payload)
            if self.table == "conversations":
                row.setdefault("step", "menu")
                row.setdefault("data", {})
                row.setdefault("quiet_until", None)
            rows.append(row)
            return SimpleNamespace(data=[project_row(row, self._selected_cols)])

        raise AssertionError(f"Unsupported op: {self._op}")


class FakeDB:
    def __init__(self) -> None:
        self.next_id = 0
        self.tables: dict[str, list[dict]] = {
            "organizers": [
                {"id": "org-1", "tg_chat_id": 111, "contact_name": "Sophea", "org_name": "Run Club", "phone": "012345678"},
                {"id": "org-2", "tg_chat_id": 222, "contact_name": "Other", "org_name": "Other Org", "phone": "088888888"},
            ],
            "conversations": [
                {"organizer_id": "org-1", "step": "menu", "data": {}, "quiet_until": None},
                {"organizer_id": "org-2", "step": "menu", "data": {}, "quiet_until": None},
            ],
            "bot_answers": [],
            "bot_questions": [],
            "requests": [],
            "offers": [],
            "drafts": [],
            "messages": [],
            "info_requests": [],
            "settings": [{"id": 1, "contact_days": 3, "group_alerts": True, "max_proposals_per_day": 3, "max_wrong_files_per_day": 3}],
        }

    def table(self, name: str) -> FakeQuery:
        self.tables.setdefault(name, [])
        return FakeQuery(self, name)


class FakeTelegram:
    def __init__(self) -> None:
        self.next_id = 600
        self.sent: list[dict] = []
        self.fail_group = False

    def send_message(self, chat_id: int, text: str) -> int:
        if chat_id == -100999 and self.fail_group:
            raise RuntimeError("group down")
        self.next_id += 1
        self.sent.append({"chat_id": chat_id, "text": text, "buttons": None, "tg_id": self.next_id})
        return self.next_id

    def send_buttons(self, chat_id: int, text: str, markup) -> int:
        self.next_id += 1
        self.sent.append({"chat_id": chat_id, "text": text, "buttons": markup, "tg_id": self.next_id})
        return self.next_id

    def answer_callback(self, callback_query_id: str, text: str | None = None) -> None:
        return None

    def remove_buttons(self, chat_id: int, message_id: int) -> None:
        return None


def _txt(chat_id: int, text: str, msg_id: int = 10) -> dict:
    return {"update_id": msg_id, "message": {"message_id": msg_id, "chat": {"id": chat_id, "type": "private"}, "text": text}}


def _btn(chat_id: int, data: str, msg_id: int = 20, cb_id: str = "cb-1") -> dict:
    return {
        "update_id": msg_id + 1000,
        "callback_query": {
            "id": cb_id,
            "data": data,
            "message": {"message_id": msg_id, "chat": {"id": chat_id, "type": "private"}},
        },
    }


def _labels(markup) -> list[str]:
    return [b["text"] for row in (markup or []) for b in row]


@pytest.fixture
def env(monkeypatch):
    fake_db = FakeDB()
    fake_tg = FakeTelegram()
    monkeypatch.setenv("TELEGRAM_STAFF_GROUP_ID", "-100999")
    monkeypatch.setenv("FRONTEND_URL", "https://portal.example.com")
    settings.cache_clear()
    monkeypatch.setattr(store, "db", lambda: fake_db)
    monkeypatch.setattr(supabase, "db", lambda: fake_db)
    monkeypatch.setattr(telegram, "send_message", fake_tg.send_message)
    monkeypatch.setattr(telegram, "send_buttons", fake_tg.send_buttons)
    monkeypatch.setattr(telegram, "answer_callback", fake_tg.answer_callback)
    monkeypatch.setattr(telegram, "remove_buttons", fake_tg.remove_buttons)
    monkeypatch.setattr(
        match_question_mod,
        "match_question",
        lambda q, ans: {"label": "offer", "answer_ids": []},
        raising=False,
    )
    yield fake_db, fake_tg
    settings.cache_clear()


def test_parse_typed_offer_strict_includes_and_bad_amounts():
    # Amount only — conversational lead-in is NEVER saved as includes.
    r1 = parse_answers.parse_typed_offer("Can you give us $8,000?")
    assert (r1.amount, r1.includes, r1.error) == (8000, None, None)

    # Explicit "with ..." strips "?" and keeps clean text.
    r2 = parse_answers.parse_typed_offer("Could you do $5,000 with two booths?")
    assert (r2.amount, r2.includes, r2.error) == (5000, "Two booths", None)

    # Two amounts, Riel, and cents return WRONG_AMOUNT (never guessed).
    assert parse_answers.parse_typed_offer("How about $3,000 or $5,000?").error == messages.WRONG_AMOUNT
    assert parse_answers.parse_typed_offer("Can you give 500,000 riel?").error == messages.WRONG_AMOUNT
    assert parse_answers.parse_typed_offer("Could you do $1,500.50?").error == messages.WRONG_AMOUNT


def test_no_open_or_approved_request_sends_no_request_and_nothing_to_staff(env):
    db, tg = env
    db.tables["requests"].append(
        {"id": "r-dec", "organizer_id": "org-1", "name": "Old", "status": "declined", "submitted_at": "2026-12-01"}
    )
    handlers.handle(_txt(111, "Can you give us $8,000?"))
    assert tg.sent[-1]["text"] == messages.TYPED_OFFER_NO_REQUEST
    assert _labels(tg.sent[-1]["buttons"]) == [buttons.LABEL_SEND, buttons.LABEL_BACK_TO_MENU]
    assert db.tables["bot_questions"][-1]["sent_to_staff"] is False
    assert all(not m["needs_reply"] for m in db.tables["messages"])


def test_open_offer_routes_to_counter_with_prefilled_amount_or_counter_ask(env):
    db, tg = env
    db.tables["requests"].append(
        {"id": "req-1", "organizer_id": "org-1", "name": "Night Run", "status": "offered", "submitted_at": "2026-12-20"}
    )
    db.tables["offers"].append(
        {"id": "off-1", "request_id": "req-1", "amount": 4000, "includes": "Booth", "status": "open", "ends_at": "2027-01-02T16:59:00+00:00"}
    )

    # 1. Amount only -> TYPED_OFFER_OPEN then COUNTER_INCLUDES (nothing to staff!).
    handlers.handle(_txt(111, "Can you give us $8,000?", msg_id=1))
    assert [m["text"] for m in tg.sent[-2:]] == [messages.TYPED_OFFER_OPEN, messages.COUNTER_INCLUDES]
    assert db.tables["conversations"][0]["step"] == "counter"
    assert db.tables["conversations"][0]["data"]["counter"]["amount"] == 8000
    assert db.tables["conversations"][0]["data"]["counter"]["includes"] is None
    assert db.tables["bot_questions"][-1]["sent_to_staff"] is False
    assert all(not m["needs_reply"] for m in db.tables["messages"])

    # 2. Both amount and "with two booths?" -> TYPED_OFFER_OPEN then COUNTER_CHECK!
    handlers.handle(_txt(111, "/menu", msg_id=2))
    handlers.handle(_txt(111, "Could you do $5,000 with two booths?", msg_id=3))
    assert tg.sent[-2]["text"] == messages.TYPED_OFFER_OPEN
    assert tg.sent[-1]["text"] == messages.COUNTER_CHECK.format(amount="$5,000", includes="Two booths")

    # 3. Two amounts / Riel / cents -> TYPED_OFFER_OPEN then COUNTER_ASK.
    for bad_msg, mid in (("$3,000 or $5,000?", 4), ("500,000 riel?", 6), ("$1,500.50?", 8)):
        handlers.handle(_txt(111, "/menu", msg_id=mid - 1 if mid > 4 else 100))
        handlers.handle(_txt(111, bad_msg, msg_id=mid))
        assert [m["text"] for m in tg.sent[-2:]] == [messages.TYPED_OFFER_OPEN, messages.COUNTER_ASK]


@pytest.mark.parametrize("status", ["submitted", "info", "in_discussion", "expired", "approved"])
def test_other_open_or_approved_statuses_update_message_to_typed_offer_and_alert(env, status):
    db, tg = env
    db.tables["requests"].append(
        {"id": "req-1", "organizer_id": "org-1", "name": "Night Run", "status": status, "submitted_at": "2026-12-20"}
    )
    tg.fail_group = False
    handlers.handle(_txt(111, "Can you give us $8,000?", msg_id=10))

    org_msgs = [m for m in db.tables["messages"] if m["sender"] == "organizer"]
    assert len(org_msgs) == 1
    assert org_msgs[0]["kind"] == "typed_offer"
    assert org_msgs[0]["request_id"] == "req-1"
    assert org_msgs[0]["needs_reply"] is True
    assert db.tables["bot_questions"][-1]["sent_to_staff"] is True
    assert tg.sent[-2]["text"] == messages.TYPED_OFFER_SENT
    assert _labels(tg.sent[-2]["buttons"]) == [buttons.LABEL_BACK_TO_MENU]
    assert tg.sent[-1]["chat_id"] == -100999
    assert tg.sent[-1]["text"] == "Offer in the chat: Night Run\nhttps://portal.example.com/requests/req-1"


def test_which_event_offer_ended_while_choosing_wrong_org_and_something_else(env):
    db, tg = env
    db.tables["requests"].extend(
        [
            {"id": "req-1", "organizer_id": "org-1", "name": "Night Run", "status": "offered", "submitted_at": "2026-12-20"},
            {"id": "req-2", "organizer_id": "org-1", "name": "Food Fair", "status": "submitted", "submitted_at": "2026-12-21"},
            {"id": "req-other", "organizer_id": "org-2", "name": "Secret Event", "status": "submitted", "submitted_at": "2026-12-22"},
        ]
    )
    db.tables["offers"].append(
        {"id": "off-1", "request_id": "req-1", "amount": 4000, "includes": "Booth", "status": "open", "ends_at": "2027-01-02T16:59:00+00:00"}
    )

    handlers.handle(_txt(111, "Can you give us $8,000?", msg_id=1))
    assert tg.sent[-1]["text"] == messages.WHICH_EVENT

    # Wrong organizer request id cannot be attached.
    handlers.handle(_btn(111, f"{buttons.ASK_REQ_PREFIX}req-other", msg_id=2, cb_id="cb-bad"))
    assert tg.sent[-1]["text"] == messages.ASK_TEAM

    # Re-ask, then end the offer while the organizer is choosing -> must go to STAFF, not counter!
    handlers.handle(_txt(111, "/menu", msg_id=3))
    handlers.handle(_txt(111, "Can you give us $8,000?", msg_id=4))
    db.tables["offers"][0]["status"] = "ended"
    tg.fail_group = True  # alert fails, message must STILL be saved!
    handlers.handle(_btn(111, f"{buttons.ASK_REQ_PREFIX}req-1", msg_id=5, cb_id="cb-ended"))
    assert tg.sent[-1]["text"] == messages.TYPED_OFFER_SENT
    last_org = [m for m in db.tables["messages"] if m["sender"] == "organizer" and m["kind"] == "typed_offer"][-1]
    assert last_org["request_id"] == "req-1"
    assert last_org["needs_reply"] is True

    # "Something else" -> kind=typed_offer, request_id=None, GROUP_QUESTION alert.
    tg.fail_group = False
    handlers.handle(_txt(111, "Can we discuss $9,000?", msg_id=6))
    handlers.handle(_btn(111, buttons.ASK_REQ_OTHER, msg_id=7, cb_id="cb-other"))
    assert tg.sent[-2]["text"] == messages.TYPED_OFFER_SENT
    assert tg.sent[-1]["text"] == "New question: Sophea, Run Club\nhttps://portal.example.com/chat"
    last_other = [m for m in db.tables["messages"] if m["body"] == "Can we discuss $9,000?"][0]
    assert last_other["kind"] == "typed_offer"
    assert last_other["request_id"] is None
    assert last_other["needs_reply"] is True


def test_offer_in_form_counter_answer_and_quiet_time_behaviors(env):
    db, tg = env
    # 1. During missing details: OFFER_IN_FORM, then repeats current step, nothing to staff.
    db.tables["drafts"].append(
        {
            "id": "d-1",
            "organizer_id": "org-1",
            "file_id": "f-1",
            "status": "open",
            "missing": ["venue"],
            "fields": {"name": "Run", "event_type": "Sports", "city": "Phnom Penh", "event_date": "2027-03-14", "venue": None, "people": 1000, "support_amount": 3000, "support_note": "", "packages": []},
        }
    )
    db.tables["conversations"][0].update(step="draft_missing", data={"last_missing": ["venue"]})
    handlers.handle(_txt(111, "Can you give us $8,000?", msg_id=1))
    assert tg.sent[-2]["text"] == messages.OFFER_IN_FORM
    assert messages.ASK_VENUE in tg.sent[-1]["text"]
    assert db.tables["bot_questions"][-1]["sent_to_staff"] is False

    # 2. During quiet time: unchanged, message goes straight to staff (not typed_offer).
    db.tables["conversations"][0].update(
        step="menu",
        data={},
        quiet_until=(datetime.now(timezone.utc) + timedelta(hours=6)).isoformat(),
    )
    handlers.handle(_txt(111, "Can you do $6,000?", msg_id=2))
    quiet_msg = [m for m in db.tables["messages"] if m["body"] == "Can you do $6,000?"][0]
    assert quiet_msg["kind"] == "message"
    assert quiet_msg["needs_reply"] is True
