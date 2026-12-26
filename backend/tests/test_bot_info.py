from copy import deepcopy
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.bot import after_read, buttons, handlers, messages, store, tell_event
from app.config import settings
from app.services import supabase, telegram
from app.services.supabase import RuleError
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
        return self

    def limit(self, count: int) -> "FakeQuery":
        self._limit = count
        return self

    def _matches(self, row: dict) -> bool:
        for col, op, expected in self._filters:
            actual = _json_path_get(row, col)
            if op == "eq" and actual != expected:
                return False
            if op == "is" and expected == "null" and actual is not None:
                return False
            if op == "gte" and (actual is None or str(actual) < str(expected)):
                return False
        return True

    def execute(self) -> SimpleNamespace:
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
                row.setdefault("needs_reply", False)
                row.setdefault("created_at", self.db.now_iso())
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
                row.setdefault("quiet_until", None)
            rows.append(row)
            return SimpleNamespace(data=[deepcopy(row)])

        raise AssertionError(f"Unsupported op: {self._op}")


class FakeDB:
    def __init__(self) -> None:
        self.next_id = 0
        self.clock = datetime(2026, 12, 26, 8, 0, 0, tzinfo=timezone.utc)
        self.tables: dict[str, list[dict]] = {
            "organizers": [
                {"id": "org-1", "tg_chat_id": 111, "contact_name": "Sophea", "org_name": "Run Club", "phone": "012345678"},
                {"id": "org-2", "tg_chat_id": 222, "contact_name": "Other", "org_name": "Other Org", "phone": "088888888"},
            ],
            "conversations": [
                {"organizer_id": "org-1", "step": "menu", "data": {}, "quiet_until": None},
                {"organizer_id": "org-2", "step": "menu", "data": {}, "quiet_until": None},
            ],
            "requests": [
                {
                    "id": "req-1",
                    "organizer_id": "org-1",
                    "name": "Night Run",
                    "contact_name": "Sophea",
                    "org_name": "Run Club",
                    "phone": "012345678",
                    "status": "info",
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
            "settings": [
                {"id": 1, "contact_days": 3, "group_alerts": True, "max_proposals_per_day": 3, "max_wrong_files_per_day": 3}
            ],
        }

    def now_iso(self) -> str:
        ts = self.clock.isoformat()
        self.clock += timedelta(seconds=1)
        return ts

    def table(self, name: str) -> FakeQuery:
        self.tables.setdefault(name, [])
        return FakeQuery(self, name)


class FakeTelegram:
    def __init__(self) -> None:
        self.next_id = 400
        self.sent: list[dict] = []
        self.removed: list[tuple[int, int]] = []
        self.downloads: list[str] = []

    def send_message(self, chat_id: int, text: str) -> int:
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
        self.removed.append((chat_id, message_id))

    def download_file(self, file_id: str) -> bytes:
        self.downloads.append(file_id)
        return b"%PDF-1.4"


def _btn(chat_id: int, data: str, msg_id: int, cb_id: str = "cb-1") -> dict:
    return {
        "update_id": msg_id + 1000,
        "callback_query": {
            "id": cb_id,
            "data": data,
            "message": {"message_id": msg_id, "chat": {"id": chat_id, "type": "private"}},
        },
    }


def _txt(chat_id: int, text: str, msg_id: int = 10) -> dict:
    return {
        "update_id": msg_id,
        "message": {"message_id": msg_id, "chat": {"id": chat_id, "type": "private"}, "text": text},
    }


def _doc(chat_id: int, msg_id: int = 20) -> dict:
    return {
        "update_id": msg_id,
        "message": {
            "message_id": msg_id,
            "chat": {"id": chat_id, "type": "private"},
            "document": {"file_id": "f1", "file_name": "a.pdf", "mime_type": "application/pdf", "file_size": 100},
        },
    }


def _labels(markup) -> list[str]:
    return [b["text"] for row in (markup or []) for b in row]


@pytest.fixture
def env(monkeypatch):
    fake_db = FakeDB()
    fake_tg = FakeTelegram()
    answer_calls: list[tuple[int, int, str]] = []

    monkeypatch.setenv("TELEGRAM_STAFF_GROUP_ID", "-100777")
    monkeypatch.setenv("FRONTEND_URL", "https://portal.example.com")
    settings.cache_clear()

    monkeypatch.setattr(store, "db", lambda: fake_db)
    monkeypatch.setattr(supabase, "db", lambda: fake_db)
    monkeypatch.setattr(telegram, "send_message", fake_tg.send_message)
    monkeypatch.setattr(telegram, "send_buttons", fake_tg.send_buttons)
    monkeypatch.setattr(telegram, "answer_callback", fake_tg.answer_callback)
    monkeypatch.setattr(telegram, "remove_buttons", fake_tg.remove_buttons)
    monkeypatch.setattr(telegram, "download_file", fake_tg.download_file)

    def fake_answer_info(info_id: int, chat_id: int, text: str) -> None:
        info = next((i for i in fake_db.tables["info_requests"] if i["id"] == info_id), None)
        if not info:
            raise RuleError("not_found")
        req = next((r for r in fake_db.tables["requests"] if r["id"] == info["request_id"]), None)
        org = next((g for g in fake_db.tables["organizers"] if g["id"] == req["organizer_id"]), None)
        if org["tg_chat_id"] != chat_id:
            raise RuleError("not_found")
        if info["answered_at"] is not None or req["status"] in ("approved", "declined", "closed"):
            raise RuleError("already_changed")
        info["answered_at"] = fake_db.now_iso()
        fake_db.tables["messages"].append(
            {
                "id": 999,
                "organizer_id": org["id"],
                "request_id": req["id"],
                "sender": "organizer",
                "kind": "info_answer",
                "body": text,
                "needs_reply": True,
            }
        )
        answer_calls.append((info_id, chat_id, text))

    monkeypatch.setattr(supabase, "answer_info", fake_answer_info)
    yield fake_db, fake_tg, answer_calls
    settings.cache_clear()


def test_info_asked_picks_closest_adds_open_offer_and_sets_answer_step_when_idle(env):
    db, tg, _ = env
    db.tables["offers"].append(
        {
            "id": "off-1",
            "request_id": "req-1",
            "amount": 4000,
            "includes": "Booth",
            "status": "open",
            "ends_at": "2027-01-02T16:59:00+00:00",
            "delivered_at": "2026-12-26T01:00:00+00:00",
        }
    )
    db.tables["info_requests"].extend(
        [
            {"id": 1, "request_id": "req-1", "question": "How many?", "asked_at": "2026-12-26T07:00:00+00:00", "answered_at": None},
            {"id": 2, "request_id": "req-1", "question": "How many?", "asked_at": "2026-12-26T07:59:59+00:00", "answered_at": None},
            {"id": 3, "request_id": "req-1", "question": "Done?", "asked_at": "2026-12-26T07:50:00+00:00", "answered_at": "2026-12-26T07:55:00+00:00"},
        ]
    )
    db.tables["request_events"].extend(
        [
            {"id": 10, "request_id": "req-1", "kind": "info_asked", "note": "How many?", "created_at": "2026-12-26T08:00:00+00:00"},
            {"id": 11, "request_id": "req-1", "kind": "info_asked", "note": "Done?", "created_at": "2026-12-26T08:00:00+00:00"},
        ]
    )

    tell_event.tell_event(10)
    tell_event.tell_event(10)  # duplicate for same event sends only once
    tell_event.tell_event(11)  # already answered sends nothing

    assert len(tg.sent) == 1
    assert tg.sent[0]["text"] == (
        "We have a question about Night Run:\n\nHow many?\n\n"
        "Our offer is still open until 2 January 2027."
    )
    assert _labels(tg.sent[0]["buttons"]) == [buttons.LABEL_ANSWER]
    assert tg.sent[0]["buttons"][0][0]["callback_data"] == "info:answer:2"
    assert db.tables["conversations"][0]["step"] == "answer"
    assert db.tables["conversations"][0]["data"]["answer"]["info_id"] == 2


def test_same_question_asked_twice_sends_both_questions(env):
    db, tg, _ = env
    db.tables["info_requests"].append(
        {"id": 1, "request_id": "req-1", "question": "How many people came last year?", "asked_at": "2026-12-26T08:00:00+00:00", "answered_at": None}
    )
    db.tables["request_events"].append(
        {"id": 1, "request_id": "req-1", "kind": "info_asked", "note": "How many people came last year?", "created_at": "2026-12-26T08:00:00+00:00"}
    )
    db.clock = datetime(2026, 12, 26, 8, 0, 1, tzinfo=timezone.utc)
    tell_event.tell_event(1)
    tell_event.tell_event(1)  # same event -> still only one message
    assert len(tg.sent) == 1

    # Staff asks the exact same question again later -> organizer MUST get both.
    db.tables["info_requests"].append(
        {"id": 2, "request_id": "req-1", "question": "How many people came last year?", "asked_at": "2026-12-26T09:00:00+00:00", "answered_at": None}
    )
    db.tables["request_events"].append(
        {"id": 2, "request_id": "req-1", "kind": "info_asked", "note": "How many people came last year?", "created_at": "2026-12-26T09:00:00+00:00"}
    )
    db.clock = datetime(2026, 12, 26, 9, 0, 1, tzinfo=timezone.utc)
    tell_event.tell_event(2)
    assert len(tg.sent) == 2


def test_info_asked_does_not_overwrite_active_draft_step(env):
    db, tg, _ = env
    db.tables["drafts"].append({"id": "d-1", "organizer_id": "org-1", "status": "open", "fields": {"name": "Other"}})
    db.tables["conversations"][0].update(step="draft_missing", data={"last_missing": ["venue"]})
    db.tables["info_requests"].append(
        {"id": 1, "request_id": "req-1", "question": "Parking?", "asked_at": "2026-12-26T08:00:00+00:00", "answered_at": None}
    )
    db.tables["request_events"].append(
        {"id": 1, "request_id": "req-1", "kind": "info_asked", "note": "Parking?", "created_at": "2026-12-26T08:00:00+00:00"}
    )

    tell_event.tell_event(1)
    assert len(tg.sent) == 1
    assert db.tables["conversations"][0]["step"] == "draft_missing"
    assert "answer" not in db.tables["conversations"][0]["data"]


def test_answer_button_question_mark_no_duplicate_row_and_continue_proposal(env):
    db, tg, answer_calls = env
    db.tables["drafts"].append({"id": "d-1", "organizer_id": "org-1", "status": "open", "fields": {"name": "Other"}})
    db.tables["info_requests"].append(
        {"id": 5, "request_id": "req-1", "question": "Stage size?", "asked_at": "2026-12-26T08:00:00+00:00", "answered_at": None}
    )

    handlers.handle(_btn(111, "info:answer:5", 80, "cb-ans"))
    assert tg.sent[-1]["text"] == messages.ANSWER_ASK
    assert db.tables["conversations"][0]["step"] == "answer"

    # Question mark is preserved word for word, and handler does NOT insert a duplicate organizer message.
    handlers.handle(_txt(111, "10m x 6m — is that enough?", msg_id=81))
    assert answer_calls == [(5, 111, "10m x 6m — is that enough?")]
    info_msgs = [m for m in db.tables["messages"] if m["sender"] == "organizer" and m["kind"] != "button"]
    assert len(info_msgs) == 1 and info_msgs[0]["kind"] == "info_answer"
    assert (111, 80) in tg.removed
    assert tg.sent[-2]["text"] == messages.ANSWER_RECEIVED
    assert buttons.LABEL_CONTINUE in _labels(tg.sent[-1]["buttons"])


def test_answer_two_taps_wrong_chat_and_closed_request(env):
    db, tg, _ = env
    db.tables["info_requests"].append(
        {"id": 5, "request_id": "req-1", "question": "Stage?", "asked_at": "2026-12-26T08:00:00+00:00", "answered_at": None}
    )

    # Wrong chat gets ANSWER_NOT_NEEDED with no details.
    handlers.handle(_btn(222, "info:answer:5", 60, "cb-w"))
    assert tg.sent[-1]["text"] == messages.ANSWER_NOT_NEEDED
    assert "Stage?" not in tg.sent[-1]["text"]

    # Request already approved -> ANSWER_NOT_NEEDED.
    db.tables["requests"][0]["status"] = "approved"
    handlers.handle(_btn(111, "info:answer:5", 61, "cb-cl"))
    assert tg.sent[-1]["text"] == messages.ANSWER_NOT_NEEDED

    # Already answered -> only removes button, sends nothing.
    db.tables["requests"][0]["status"] = "info"
    db.tables["info_requests"][0]["answered_at"] = "2026-12-26T08:10:00+00:00"
    sent_before = len(tg.sent)
    handlers.handle(_btn(111, "info:answer:5", 62, "cb-done"))
    assert (111, 62) in tg.removed
    assert len(tg.sent) == sent_before


def test_answer_file_voice_menu_pdf_finish_other_button_and_unexpected_error(env, monkeypatch):
    db, tg, _ = env
    db.tables["info_requests"].append(
        {"id": 5, "request_id": "req-1", "question": "Stage?", "asked_at": "2026-12-26T08:00:00+00:00", "answered_at": None}
    )
    handlers.handle(_btn(111, "info:answer:5", 70, "cb-a"))

    # File during answer -> NOT_PDF + ANSWER_ASK, no download.
    handlers.handle(_doc(111, msg_id=71))
    assert tg.downloads == []
    assert [m["text"] for m in tg.sent[-2:]] == [messages.NOT_PDF, messages.ANSWER_ASK]

    # Voice during answer -> NO_VOICE + ANSWER_ASK.
    handlers.handle({"update_id": 72, "message": {"message_id": 72, "chat": {"id": 111, "type": "private"}, "voice": {"file_id": "v1"}}})
    assert [m["text"] for m in tg.sent[-2:]] == [messages.NO_VOICE, messages.ANSWER_ASK]

    # Unexpected error from answer_info -> keeps step, answer state, and button!
    real_answer = supabase.answer_info
    monkeypatch.setattr(supabase, "answer_info", lambda *args: (_ for _ in ()).throw(RuntimeError("db down")))
    with pytest.raises(RuntimeError):
        handlers.handle(_txt(111, "My answer", msg_id=73))
    assert db.tables["conversations"][0]["step"] == "answer"
    assert db.tables["conversations"][0]["data"]["answer"]["info_id"] == 5
    assert (111, 70) not in tg.removed
    monkeypatch.setattr(supabase, "answer_info", real_answer)

    # /menu stops answer; question button stays open.
    handlers.handle(_txt(111, "/menu", msg_id=74))
    assert "answer" not in db.tables["conversations"][0]["data"]
    assert (111, 70) not in tg.removed

    # Tapping another button while answering stops the answer.
    handlers.handle(_btn(111, "info:answer:5", 70, "cb-a2"))
    handlers.handle(_btn(111, buttons.MENU_ASK, 75, "cb-other"))
    assert "answer" not in db.tables["conversations"][0]["data"]

    # PDF read finishing while answering stops the answer; question button stays open.
    fid = str(uuid4())
    db.tables["proposal_files"].append(
        {"id": fid, "organizer_id": "org-1", "r2_key": f"proposals/org-1/{fid}.pdf", "file_name": "p.pdf", "bytes": 100, "sha256": "a", "state": "failed", "ai_result": None}
    )
    assert store.try_set_reading_state("org-1", fid)
    handlers.handle(_btn(111, "info:answer:5", 70, "cb-a3"))
    after_read.after_read(fid)
    assert tg.sent[-1]["text"] == messages.CANT_READ
    assert "answer" not in db.tables["conversations"][0]["data"]
    assert (111, 70) not in tg.removed


def test_quiet_until_forwards_silently_including_khmer_and_keeps_commands(env):
    db, tg, _ = env
    db.tables["conversations"][0]["quiet_until"] = (datetime.now(timezone.utc) + timedelta(hours=12)).isoformat()

    # English text at menu during quiet time -> saved with needs_reply=True, no reply to organizer, one GROUP_QUESTION.
    handlers.handle(_txt(111, "Thanks, we can do Friday", msg_id=1))
    # Khmer text at menu during quiet time -> NO language check, forwarded silently to staff!
    handlers.handle(_txt(111, "សួស្តី បង", msg_id=2))

    assert [m for m in tg.sent if m["chat_id"] == 111] == []
    assert [m["chat_id"] for m in tg.sent] == [-100777]
    saved = [m for m in db.tables["messages"] if m["sender"] == "organizer"]
    assert [m["body"] for m in saved] == ["Thanks, we can do Friday", "សួស្តី បង"]
    assert all(m["needs_reply"] is True for m in saved)

    # /menu still works during quiet time.
    handlers.handle(_txt(111, "/menu", msg_id=3))
    assert tg.sent[-1]["text"] == messages.MENU


def test_info_answered_sends_group_alert_only(env):
    db, tg, _ = env
    db.tables["request_events"].append({"id": 50, "request_id": "req-1", "kind": "info_answered", "note": "500"})

    tell_event.tell_event(50)

    assert len(tg.sent) == 1
    assert tg.sent[0]["chat_id"] == -100777
    assert tg.sent[0]["text"] == "Answer received: Night Run\nhttps://portal.example.com/requests/req-1"
    assert db.tables["messages"] == []
