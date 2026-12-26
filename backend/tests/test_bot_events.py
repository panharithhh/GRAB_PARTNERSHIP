from copy import deepcopy
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.bot import after_read, buttons, group_alert, handlers, messages, store, tell_event
from app.config import settings
from app.services import supabase, telegram
from app.services.telegram import TelegramError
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

    def upsert(
        self,
        payload: dict,
        on_conflict: str = "",
        ignore_duplicates: bool = False,
    ) -> "FakeQuery":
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

    def order(self, column: str, desc: bool = False) -> "FakeQuery":
        validate_column(self.table, column)
        return self

    def filter(self, column: str, operator: str, value: object) -> "FakeQuery":
        validate_column(self.table, column)
        self._filters.append((column, operator, value))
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
        return True

    def execute(self) -> SimpleNamespace:
        if self.db.fail_table == self.table and self._op in self.db.fail_ops:
            raise RuntimeError(f"db failure on {self.table}")

        rows = self.db.tables.setdefault(self.table, [])
        if self._op == "select":
            found = [project_row(r, self._selected_cols) for r in rows if self._matches(r)]
            if self._limit is not None:
                found = found[: self._limit]
            return SimpleNamespace(data=found)

        if self._op == "insert":
            validate_write_row(self.table, self._payload, is_insert=True)
            row = deepcopy(self._payload)
            if self.table == "messages":
                self.db.next_id += 1
                row["id"] = self.db.next_id
                row.setdefault("delivery", "sent")
                row.setdefault("tg_message_id", None)
                row.setdefault("request_id", None)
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
            existing = next(
                (r for r in rows if r.get(self._on_conflict) == self._payload.get(self._on_conflict)),
                None,
            )
            if existing is not None:
                if self._ignore_duplicates:
                    return SimpleNamespace(data=[])
                validate_write_row(self.table, self._payload, is_insert=False)
                existing.update(deepcopy(self._payload))
                return SimpleNamespace(data=[deepcopy(existing)])
            validate_write_row(self.table, self._payload, is_insert=True)
            row = deepcopy(self._payload)
            if self.table == "conversations":
                row.setdefault("step", "menu")
                row.setdefault("data", {})
            rows.append(row)
            return SimpleNamespace(data=[deepcopy(row)])

        raise AssertionError(f"Unsupported op: {self._op}")


class FakeDB:
    def __init__(self, *, contact_days: int = 3, group_alerts: bool = True) -> None:
        self.next_id = 0
        self.fail_table: str | None = None
        self.fail_ops: set[str] = set()
        self.tables: dict[str, list[dict]] = {
            "organizers": [
                {
                    "id": "org-1",
                    "tg_chat_id": 111,
                    "contact_name": "New Name",
                    "org_name": "New Org",
                    "phone": "099999999",  # must NOT be used for CONTACT_SOON
                }
            ],
            "conversations": [
                {"organizer_id": "org-1", "step": "menu", "data": {}}
            ],
            "requests": [
                {
                    "id": "req-1",
                    "organizer_id": "org-1",
                    "name": "Night Run",
                    "contact_name": "Sophea",
                    "org_name": "Run Club",
                    "phone": "012345678",
                    "support_note": "request support note",
                    "agreed_includes": "request agreed includes",
                    "end_reason": None,
                    "score": 75,
                }
            ],
            "request_packages": [
                {"id": 7, "request_id": "req-1", "name": "Gold", "amount": 10000, "includes": "Booth"}
            ],
            "request_events": [],
            "messages": [],
            "drafts": [],
            "proposal_files": [],
            "settings": [
                {
                    "id": 1,
                    "contact_days": contact_days,
                    "group_alerts": group_alerts,
                    "max_proposals_per_day": 3,
                    "max_wrong_files_per_day": 3,
                }
            ],
        }

    def table(self, name: str) -> FakeQuery:
        self.tables.setdefault(name, [])
        return FakeQuery(self, name)


class FakeTelegram:
    def __init__(self) -> None:
        self.next_id = 900
        self.sent: list[dict] = []
        self.fail_error: Exception | None = None

    def send_message(self, chat_id: int, text: str) -> int:
        if self.fail_error is not None:
            raise self.fail_error
        self.next_id += 1
        self.sent.append({"chat_id": chat_id, "text": text, "buttons": None, "tg_id": self.next_id})
        return self.next_id

    def send_buttons(self, chat_id: int, text: str, markup) -> int:
        if self.fail_error is not None:
            raise self.fail_error
        self.next_id += 1
        self.sent.append({"chat_id": chat_id, "text": text, "buttons": markup, "tg_id": self.next_id})
        return self.next_id

    def answer_callback(self, callback_query_id: str, text: str | None = None) -> None:
        return None

    def remove_buttons(self, chat_id: int, message_id: int) -> None:
        return None


def _button_labels(markup) -> list[str]:
    return [btn["text"] for row in (markup or []) for btn in row]


@pytest.fixture
def env(monkeypatch):
    fake_db = FakeDB()
    fake_tg = FakeTelegram()
    monkeypatch.setenv("TELEGRAM_STAFF_GROUP_ID", "-100123456")
    monkeypatch.setenv("FRONTEND_URL", "https://portal.example.com/")
    settings.cache_clear()
    monkeypatch.setattr(store, "db", lambda: fake_db)
    monkeypatch.setattr(supabase, "db", lambda: fake_db)
    monkeypatch.setattr(supabase, "files_today", lambda _oid: {"proposals": 0, "wrong": 0})
    monkeypatch.setattr(telegram, "send_message", fake_tg.send_message)
    monkeypatch.setattr(telegram, "send_buttons", fake_tg.send_buttons)
    monkeypatch.setattr(telegram, "answer_callback", fake_tg.answer_callback)
    monkeypatch.setattr(telegram, "remove_buttons", fake_tg.remove_buttons)
    yield fake_db, fake_tg
    settings.cache_clear()


def test_approved_without_package_uses_request_phone_and_saves_request_id(env):
    db, tg = env
    db.tables["request_events"].append(
        {"id": 1, "request_id": "req-1", "kind": "approved", "amount": 5000, "package_id": None, "note": ""}
    )

    tell_event.tell_event(1)

    expected = (
        f"{messages.APPROVED.format(event='Night Run', amount='$5,000')}\n\n"
        f"{messages.CONTACT_SOON.format(days=3, phone='012345678')}"
    )
    assert tg.sent[0]["chat_id"] == 111
    assert tg.sent[0]["text"] == expected
    assert "099999999" not in expected
    assert _button_labels(tg.sent[0]["buttons"]) == [buttons.LABEL_BACK_TO_MENU]
    msg = db.tables["messages"][0]
    assert msg["request_id"] == "req-1"
    assert msg["delivery"] == "sent"
    assert msg["tg_message_id"] == tg.sent[0]["tg_id"]


def test_approved_zero_amount_uses_note_priority_and_never_sends_dollar_zero(env):
    db, tg = env
    # 1. event.note wins over agreed_includes and support_note.
    db.tables["request_events"].append(
        {"id": 1, "request_id": "req-1", "kind": "approved", "amount": 0, "package_id": None, "note": "promo codes"}
    )
    tell_event.tell_event(1)
    assert "Grab approved Night Run for promo codes." in tg.sent[-1]["text"]
    assert "$0" not in tg.sent[-1]["text"]

    # 2. agreed_includes wins when event.note is empty.
    db.tables["messages"].clear()
    db.tables["request_events"].append(
        {"id": 2, "request_id": "req-1", "kind": "approved", "amount": 0, "package_id": None, "note": ""}
    )
    tell_event.tell_event(2)
    assert "Grab approved Night Run for request agreed includes." in tg.sent[-1]["text"]
    assert "$0" not in tg.sent[-1]["text"]

    # 3. support_note used when event.note and agreed_includes are empty.
    db.tables["messages"].clear()
    db.tables["requests"][0]["agreed_includes"] = ""
    tell_event.tell_event(2)
    assert "Grab approved Night Run for request support note." in tg.sent[-1]["text"]
    assert "$0" not in tg.sent[-1]["text"]


def test_approved_with_package_sends_package_and_contact_soon(env):
    db, tg = env
    db.tables["request_events"].append(
        {"id": 3, "request_id": "req-1", "kind": "approved", "amount": 10000, "package_id": 7, "note": "Gold: Booth"}
    )

    tell_event.tell_event(3)

    expected = (
        f"{messages.APPROVED_PACKAGE.format(package='Gold', amount='$10,000', event='Night Run')}\n\n"
        f"{messages.CONTACT_SOON.format(days=3, phone='012345678')}"
    )
    assert tg.sent[0]["text"] == expected
    assert _button_labels(tg.sent[0]["buttons"]) == [buttons.LABEL_BACK_TO_MENU]


def test_staff_declined_and_submitted_and_unbuilt_kinds(env):
    db, tg = env
    db.tables["request_events"].extend(
        [
            {"id": 10, "request_id": "req-1", "kind": "staff_declined", "amount": None, "package_id": None, "note": "Outside budget"},
            {"id": 11, "request_id": "req-1", "kind": "submitted", "amount": None, "package_id": None, "note": None},
            {"id": 12, "request_id": "req-1", "kind": "offer_ended", "amount": None, "package_id": None, "note": None},
            {"id": 13, "request_id": "req-1", "kind": "still_interested", "amount": None, "package_id": None, "note": None},
            {"id": 14, "request_id": "req-1", "kind": "closed", "amount": None, "package_id": None, "note": "Date passed"},
        ]
    )

    tell_event.tell_event(10)
    assert tg.sent[0]["text"] == messages.DECLINED.format(event="Night Run", reason="Outside budget")
    assert _button_labels(tg.sent[0]["buttons"]) == [buttons.LABEL_BACK_TO_MENU]

    tell_event.tell_event(11)
    assert len(tg.sent) == 1  # submitted sends nothing

    for event_id, kind in ((99, "future_kind"),):
        db.tables["request_events"].append({"id": event_id, "request_id": "req-1", "kind": kind})
        with pytest.raises(NotImplementedError) as exc_info:
            tell_event.tell_event(event_id)
        assert kind in str(exc_info.value)


def test_tell_event_twice_sends_once_and_keeps_active_draft(env):
    db, tg = env
    db.tables["conversations"][0].update(step="draft_missing", data={"last_missing": ["venue"]})
    db.tables["drafts"].append({"id": "d-1", "organizer_id": "org-1", "status": "open", "fields": {"name": "Other Event"}})
    db.tables["request_events"].append(
        {"id": 20, "request_id": "req-1", "kind": "approved", "amount": 5000, "package_id": None, "note": ""}
    )

    tell_event.tell_event(20)
    tell_event.tell_event(20)

    assert len(tg.sent) == 1
    assert db.tables["conversations"][0]["step"] == "draft_missing"
    assert db.tables["conversations"][0]["data"] == {"last_missing": ["venue"]}
    assert db.tables["drafts"][0]["status"] == "open"


def test_tell_event_403_failed_temp_error_waiting_and_db_error_raises(env):
    db, tg = env
    db.tables["request_events"].append(
        {"id": 30, "request_id": "req-1", "kind": "approved", "amount": 5000, "package_id": None, "note": ""}
    )

    # Blocked bot (403): mark failed and finish.
    tg.fail_error = TelegramError("bot was blocked", error_code=403)
    tell_event.tell_event(30)
    assert db.tables["messages"][0]["delivery"] == "failed"

    # Temporary Telegram error: leave waiting and do not raise.
    db.tables["messages"].clear()
    tg.fail_error = TelegramError("timeout; result is unknown", error_code=None)
    tell_event.tell_event(30)
    assert db.tables["messages"][0]["delivery"] == "waiting"

    # DB failure before saving message: raise so the job retries.
    db.tables["messages"].clear()
    tg.fail_error = None
    db.fail_table = "messages"
    db.fail_ops = {"insert"}
    with pytest.raises(RuntimeError):
        tell_event.tell_event(30)


def test_group_alert_sends_plain_text_respects_switches_and_raises_on_error(env, monkeypatch):
    db, tg = env

    group_alert.group_alert("req-1")
    assert tg.sent[0]["chat_id"] == -100123456
    assert tg.sent[0]["buttons"] is None
    assert tg.sent[0]["text"] == (
        "New proposal: Night Run\n"
        "Sophea, Run Club\n"
        "https://portal.example.com/requests/req-1"
    )
    assert "012345678" not in tg.sent[0]["text"]
    assert "75" not in tg.sent[0]["text"]
    assert db.tables["messages"] == []

    # Disabled in settings -> sends nothing.
    tg.sent.clear()
    db.tables["settings"][0]["group_alerts"] = False
    group_alert.group_alert("req-1")
    assert tg.sent == []

    # Group id 0 -> sends nothing.
    db.tables["settings"][0]["group_alerts"] = True
    monkeypatch.setenv("TELEGRAM_STAFF_GROUP_ID", "0")
    settings.cache_clear()
    group_alert.group_alert("req-1")
    assert tg.sent == []

    # Telegram error raises so the job retries.
    monkeypatch.setenv("TELEGRAM_STAFF_GROUP_ID", "-100123456")
    settings.cache_clear()
    tg.fail_error = TelegramError("network error", error_code=500)
    with pytest.raises(TelegramError):
        group_alert.group_alert("req-1")


def test_after_read_temp_error_stays_waiting_and_403_marks_failed(env):
    db, tg = env

    def seed_file(state: str, ai_result: dict | None = None) -> str:
        fid = str(uuid4())
        db.tables["proposal_files"].append(
            {
                "id": fid,
                "organizer_id": "org-1",
                "r2_key": f"proposals/org-1/{fid}.pdf",
                "file_name": "p.pdf",
                "bytes": 100,
                "sha256": "abc",
                "state": state,
                "ai_result": ai_result,
            }
        )
        assert store.try_set_reading_state("org-1", fid)
        return fid

    tg.fail_error = TelegramError("temporary outage", error_code=500)
    after_read.after_read(seed_file("failed"))
    assert db.tables["messages"][-1]["delivery"] == "waiting"

    tg.fail_error = TelegramError("blocked", error_code=403)
    after_read.after_read(seed_file("not_proposal", {"is_proposal": False, "is_single_event": True}))
    assert db.tables["messages"][-1]["delivery"] == "failed"


def test_first_summary_send_failure_keeps_waiting_and_continue_shows_summary(env):
    db, tg = env
    fid = str(uuid4())
    db.tables["proposal_files"].append(
        {
            "id": fid,
            "organizer_id": "org-1",
            "r2_key": f"proposals/org-1/{fid}.pdf",
            "file_name": "p.pdf",
            "bytes": 100,
            "sha256": "abc",
            "state": "proposal",
            "ai_result": {"is_proposal": True, "is_single_event": True},
        }
    )
    db.tables["drafts"].append(
        {
            "id": "draft-1",
            "organizer_id": "org-1",
            "file_id": fid,
            "status": "open",
            "missing": [],
            "fields": {
                "name": "Khmer Food Fair",
                "event_type": "Festival",
                "city": "Siem Reap",
                "event_date": "2027-03-14",
                "venue": "Riverside Park",
                "people": 1200,
                "support_amount": 5000,
                "support_note": "",
                "packages": [],
            },
        }
    )
    assert store.try_set_reading_state("org-1", fid)

    # First summary fails temporarily -> message stays "waiting", no summary_message_id saved.
    tg.fail_error = TelegramError("timeout", error_code=None)
    after_read.after_read(fid)
    assert db.tables["messages"][-1]["delivery"] == "waiting"
    assert "summary_message_id" not in db.tables["conversations"][0]["data"]

    # Telegram recovers; organizer taps "Continue my proposal" -> summary shown with Confirm & Edit.
    tg.fail_error = None
    handlers.handle(
        {
            "update_id": 500,
            "callback_query": {
                "id": "cb-cont",
                "data": buttons.DRAFT_CONTINUE,
                "message": {"message_id": 10, "chat": {"id": 111, "type": "private"}},
            },
        }
    )
    assert messages.CHECK_DETAILS in tg.sent[-1]["text"]
    assert _button_labels(tg.sent[-1]["buttons"]) == [buttons.LABEL_CONFIRM, buttons.LABEL_EDIT]
    assert db.tables["conversations"][0]["data"]["summary_message_id"] == tg.sent[-1]["tg_id"]
