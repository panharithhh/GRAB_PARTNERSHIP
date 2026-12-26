from copy import deepcopy
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.bot import buttons, handlers, messages, store
from app.services import telegram
from app.services.telegram import TelegramError
from tests.fakedb import get_table_schema, parse_select_columns, project_row, validate_column, validate_write_row


class FakeQuery:
    def __init__(self, fake_db: "FakeDB", table: str) -> None:
        get_table_schema(table)
        self.db = fake_db
        self.table = table
        self._op = "select"
        self._selected_cols: list[str] | None = None
        self._payload = None
        self._on_conflict = None
        self._ignore_duplicates = False
        self._filters: list[tuple[str, object]] = []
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
        self._filters.append((column, value))
        return self

    def order(self, column: str, desc: bool = False) -> "FakeQuery":
        validate_column(self.table, column)
        return self

    def is_(self, column: str, _value: object) -> "FakeQuery":
        validate_column(self.table, column)
        self._filters.append((column, None))
        return self

    def limit(self, count: int) -> "FakeQuery":
        self._limit = count
        return self

    def _matches(self, row: dict) -> bool:
        return all(row.get(col) == val for col, val in self._filters)

    def execute(self) -> SimpleNamespace:
        rows = self.db.tables[self.table]
        if self._op == "select":
            found = [project_row(r, self._selected_cols) for r in rows if self._matches(r)]
            if self._limit is not None:
                found = found[: self._limit]
            return SimpleNamespace(data=found)

        if self._op == "insert":
            validate_write_row(self.table, self._payload, is_insert=True)
            row = deepcopy(self._payload)
            if self.table == "messages":
                self.db.next_message_id += 1
                row["id"] = self.db.next_message_id
                row.setdefault("delivery", "sent")
                row.setdefault("tg_message_id", None)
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
            conflict_key = self._on_conflict
            existing = next((r for r in rows if r.get(conflict_key) == self._payload.get(conflict_key)), None)
            if existing is not None:
                if self._ignore_duplicates:
                    return SimpleNamespace(data=[])
                validate_write_row(self.table, self._payload, is_insert=False)
                existing.update(deepcopy(self._payload))
                return SimpleNamespace(data=[deepcopy(existing)])
            validate_write_row(self.table, self._payload, is_insert=True)
            row = deepcopy(self._payload)
            if self.table == "organizers":
                row.setdefault("id", str(uuid4()))
                row.setdefault("contact_name", None)
                row.setdefault("org_name", None)
                row.setdefault("phone", None)
            elif self.table == "conversations":
                row.setdefault("step", "menu")
                row.setdefault("data", {})
            rows.append(row)
            return SimpleNamespace(data=[deepcopy(row)])

        raise AssertionError(f"Unsupported op: {self._op}")


class FakeDB:
    def __init__(self, max_per_day: int = 3) -> None:
        self.next_message_id = 0
        self.tables: dict[str, list[dict]] = {
            "organizers": [],
            "conversations": [],
            "messages": [],
            "requests": [],
            "settings": [{"id": 1, "max_proposals_per_day": max_per_day}],
        }

    def table(self, name: str) -> FakeQuery:
        self.tables.setdefault(name, [])
        return FakeQuery(self, name)


class FakeTelegram:
    def __init__(self) -> None:
        self.next_id = 100
        self.sent: list[dict] = []
        self.answered: list[str] = []
        self.removed: list[tuple[int, int]] = []
        self.fail_send: Exception | None = None
        self.fail_answer: Exception | None = None
        self.fail_remove: Exception | None = None

    def send_message(self, chat_id: int, text: str) -> int:
        if self.fail_send is not None:
            raise self.fail_send
        self.next_id += 1
        self.sent.append({"chat_id": chat_id, "text": text, "buttons": None, "tg_id": self.next_id})
        return self.next_id

    def send_buttons(self, chat_id: int, text: str, reply_markup: list[list[dict[str, str]]]) -> int:
        if self.fail_send is not None:
            raise self.fail_send
        self.next_id += 1
        self.sent.append({"chat_id": chat_id, "text": text, "buttons": reply_markup, "tg_id": self.next_id})
        return self.next_id

    def answer_callback(self, callback_query_id: str, text: str | None = None) -> None:
        if self.fail_answer is not None:
            raise self.fail_answer
        self.answered.append(callback_query_id)

    def remove_buttons(self, chat_id: int, message_id: int) -> None:
        if self.fail_remove is not None:
            raise self.fail_remove
        self.removed.append((chat_id, message_id))


def _msg_update(chat_id: int, text: str | None = None, *, chat_type: str = "private", msg_id: int = 1, extra: dict | None = None) -> dict:
    msg: dict = {"message_id": msg_id, "chat": {"id": chat_id, "type": chat_type}}
    if text is not None:
        msg["text"] = text
    if extra:
        msg.update(extra)
    return {"update_id": msg_id, "message": msg}


def _btn_update(chat_id: int, data: str, *, chat_type: str = "private", msg_id: int = 10, cb_id: str = "cb-1") -> dict:
    return {
        "update_id": msg_id + 100,
        "callback_query": {
            "id": cb_id,
            "data": data,
            "message": {"message_id": msg_id, "chat": {"id": chat_id, "type": chat_type}},
        },
    }


def _button_labels(markup: list[list[dict[str, str]]]) -> list[str]:
    return [btn["text"] for row in markup for btn in row]


@pytest.fixture
def env(monkeypatch):
    fake_db = FakeDB(max_per_day=5)
    fake_tg = FakeTelegram()
    monkeypatch.setattr(store, "db", lambda: fake_db)
    monkeypatch.setattr(telegram, "send_message", fake_tg.send_message)
    monkeypatch.setattr(telegram, "send_buttons", fake_tg.send_buttons)
    monkeypatch.setattr(telegram, "answer_callback", fake_tg.answer_callback)
    monkeypatch.setattr(telegram, "remove_buttons", fake_tg.remove_buttons)
    return fake_db, fake_tg


def test_first_start_creates_rows_and_hides_my_proposals(env):
    db, tg = env
    handlers.handle(_msg_update(101, "/start", msg_id=1))

    assert len(db.tables["organizers"]) == 1
    assert db.tables["conversations"][0]["step"] == "menu"
    assert tg.sent[0]["text"] == messages.START
    assert _button_labels(tg.sent[0]["buttons"]) == [buttons.LABEL_SEND, buttons.LABEL_ASK]

    assert [m["sender"] for m in db.tables["messages"]] == ["organizer", "bot"]
    bot_msg = db.tables["messages"][1]
    assert bot_msg["delivery"] == "sent"
    assert bot_msg["tg_message_id"] == tg.sent[0]["tg_id"]


def test_menu_shows_my_proposals_when_organizer_has_one(env):
    db, tg = env
    org = store.get_or_create_organizer(101)
    db.tables["requests"].append({"id": "req-1", "organizer_id": org["id"]})

    handlers.handle(_msg_update(101, "/menu"))

    assert tg.sent[0]["text"] == messages.MENU
    assert _button_labels(tg.sent[0]["buttons"]) == [
        buttons.LABEL_SEND,
        buttons.LABEL_MINE,
        buttons.LABEL_ASK,
    ]


def test_all_contact_details_at_once_newlines_and_commas(env):
    db, tg = env
    handlers.handle(_btn_update(101, buttons.MENU_SEND))
    assert db.tables["conversations"][0]["step"] == "contact"
    assert tg.sent[-1]["text"] == messages.CONTACT
    assert _button_labels(tg.sent[-1]["buttons"]) == [buttons.LABEL_BACK_TO_MENU]

    handlers.handle(_msg_update(101, "Sophea\nABC Co., Ltd\n012.345.678", msg_id=2))
    org = db.tables["organizers"][0]
    assert org["contact_name"] == "Sophea"
    assert org["org_name"] == "ABC Co., Ltd"
    assert org["phone"] == "012.345.678"
    assert db.tables["conversations"][0]["step"] == "send_pdf"
    assert tg.sent[-1]["text"] == messages.SEND_PDF.format(max=5)
    assert _button_labels(tg.sent[-1]["buttons"]) == [buttons.LABEL_BACK_TO_MENU]

    # Single-line comma-separated version for another organizer.
    handlers.handle(_btn_update(202, buttons.MENU_SEND, msg_id=20, cb_id="cb-2"))
    handlers.handle(_msg_update(202, "Dara, Youth Club, +855 12 345 678", msg_id=21))
    org2 = next(o for o in db.tables["organizers"] if o["tg_chat_id"] == 202)
    assert org2["contact_name"] == "Dara"
    assert org2["org_name"] == "Youth Club"
    assert org2["phone"] == "+855 12 345 678"


def test_phone_in_first_line_and_labels(env):
    db, tg = env
    handlers.handle(_btn_update(101, buttons.MENU_SEND))
    handlers.handle(_msg_update(101, "012.345.678\nSophea\nABC Co., Ltd", msg_id=2))
    org = db.tables["organizers"][0]
    assert org["phone"] == "012.345.678"
    assert org["contact_name"] == "Sophea"
    assert org["org_name"] == "ABC Co., Ltd"

    handlers.handle(_btn_update(202, buttons.MENU_SEND, msg_id=30, cb_id="cb-2"))
    handlers.handle(
        _msg_update(202, "1. Name: Dara\n2. Org: Campus Events\n3. Phone: 099.888.777", msg_id=31)
    )
    org2 = next(o for o in db.tables["organizers"] if o["tg_chat_id"] == 202)
    assert org2["contact_name"] == "Dara"
    assert org2["org_name"] == "Campus Events"
    assert org2["phone"] == "099.888.777"


def test_only_name_asks_only_for_missing_fields(env):
    db, tg = env
    handlers.handle(_btn_update(101, buttons.MENU_SEND))
    handlers.handle(_msg_update(101, "Sophea", msg_id=2))

    assert db.tables["organizers"][0]["contact_name"] == "Sophea"
    assert tg.sent[-1]["text"] == (
        f"{messages.THANK_YOU}\n\n{messages.STILL_MISSING}\n"
        f"1. {messages.ASK_ORGANIZATION}\n"
        f"2. {messages.ASK_PHONE}"
    )
    assert _button_labels(tg.sent[-1]["buttons"]) == [buttons.LABEL_BACK_TO_MENU]


def test_short_phone_and_too_long_phone(env):
    db, tg = env
    handlers.handle(_btn_update(101, buttons.MENU_SEND))
    handlers.handle(_msg_update(101, "Sophea\nABC Club\n12345", msg_id=2))

    org = db.tables["organizers"][0]
    assert org["contact_name"] == "Sophea"
    assert org["org_name"] == "ABC Club"
    assert org["phone"] is None
    assert tg.sent[-1]["text"] == (
        f"{messages.PHONE_TOO_SHORT}\n\n{messages.STILL_MISSING}\n"
        f"1. {messages.ASK_PHONE}"
    )

    handlers.handle(_msg_update(101, "01234567890123456", msg_id=3))
    assert db.tables["organizers"][0]["phone"] is None
    assert tg.sent[-1]["text"] == (
        f"{messages.PHONE_NOT_VALID}\n\n{messages.STILL_MISSING}\n"
        f"1. {messages.ASK_PHONE}"
    )

    handlers.handle(_msg_update(101, "012.345.678", msg_id=4))
    assert db.tables["organizers"][0]["phone"] == "012.345.678"
    assert db.tables["conversations"][0]["step"] == "send_pdf"


def test_second_visit_skips_contact_step(env):
    db, tg = env
    org = store.get_or_create_organizer(101)
    store.update_organizer_contact(
        org["id"],
        {"contact_name": "Sophea", "org_name": "ABC Club", "phone": "012345678"},
    )
    handlers.handle(_btn_update(101, buttons.MENU_SEND))

    assert db.tables["conversations"][0]["step"] == "send_pdf"
    assert tg.sent[-1]["text"] == messages.SEND_PDF.format(max=5)


def test_khmer_voice_greeting_and_greeting_in_sentence(env):
    db, tg = env
    handlers.handle(_msg_update(101, "សួស្តី", msg_id=1))
    assert tg.sent[-1]["text"] == messages.ENGLISH_ONLY

    handlers.handle(_msg_update(101, extra={"voice": {"file_id": "v1"}}, msg_id=2))
    assert tg.sent[-1]["text"] == messages.NO_VOICE

    handlers.handle(_msg_update(101, "hi!", msg_id=3))
    assert tg.sent[-1]["text"] == messages.HELLO
    assert db.tables["conversations"][0]["step"] == "menu"

    # In contact step, a greeting inside a longer sentence must not open the menu.
    handlers.handle(_btn_update(101, buttons.MENU_SEND, msg_id=4))
    handlers.handle(_msg_update(101, "Hello, my name is Sophea", msg_id=5))
    assert db.tables["conversations"][0]["step"] == "contact"
    assert tg.sent[-1]["text"].startswith(f"{messages.THANK_YOU}\n\n{messages.STILL_MISSING}")


def test_back_to_menu_keeps_saved_contact_and_restart_persists_step(env):
    db, tg = env
    handlers.handle(_btn_update(101, buttons.MENU_SEND))
    handlers.handle(_msg_update(101, "Sophea", msg_id=2))

    # Simulate restart: step is still in DB, no in-memory state needed.
    assert db.tables["conversations"][0]["step"] == "contact"

    handlers.handle(_btn_update(101, buttons.MENU_HOME, msg_id=3, cb_id="cb-home"))
    assert db.tables["conversations"][0]["step"] == "menu"
    assert tg.sent[-1]["text"] == messages.MENU
    assert db.tables["organizers"][0]["contact_name"] == "Sophea"

    # Returning asks only for what is still missing.
    handlers.handle(_btn_update(101, buttons.MENU_SEND, msg_id=4, cb_id="cb-again"))
    handlers.handle(_msg_update(101, "ABC Co., Ltd\n012345678", msg_id=5))
    org = db.tables["organizers"][0]
    assert org["contact_name"] == "Sophea"
    assert org["org_name"] == "ABC Co., Ltd"
    assert org["phone"] == "012345678"
    assert db.tables["conversations"][0]["step"] == "send_pdf"


def test_group_and_non_message_updates_are_ignored(env):
    db, tg = env
    handlers.handle(_msg_update(-1001, "/start", chat_type="group"))
    handlers.handle(_btn_update(-1001, buttons.MENU_SEND, chat_type="supergroup"))
    handlers.handle({"update_id": 9, "edited_message": {"message_id": 1, "chat": {"id": 101, "type": "private"}, "text": "edit"}})
    handlers.handle({"update_id": 10, "my_chat_member": {"chat": {"id": 101, "type": "private"}}})

    assert db.tables["organizers"] == []
    assert db.tables["messages"] == []
    assert tg.sent == []


def test_old_button_errors_do_not_stop_reply(env):
    db, tg = env
    tg.fail_answer = TelegramError("query is too old", error_code=400)
    tg.fail_remove = TelegramError("message can't be edited", error_code=400)

    handlers.handle(_btn_update(101, buttons.MENU_SEND, msg_id=50, cb_id="old-cb"))

    assert db.tables["conversations"][0]["step"] == "contact"
    assert tg.sent[-1]["text"] == messages.CONTACT


def test_failed_send_marks_message_delivery_failed(env):
    db, tg = env
    tg.fail_send = TelegramError("blocked", error_code=403)

    handlers.handle(_msg_update(101, "/start"))

    bot_msg = db.tables["messages"][-1]
    assert bot_msg["sender"] == "bot"
    assert bot_msg["delivery"] == "failed"
    assert bot_msg["tg_message_id"] is None


def test_my_proposals_and_ask_question_placeholders_return_menu(env):
    db, tg = env
    handlers.handle(_btn_update(101, buttons.MENU_MINE, cb_id="cb-mine"))
    assert tg.sent[-1]["text"] == messages.NO_PROPOSALS

    handlers.handle(_btn_update(101, buttons.MENU_ASK, cb_id="cb-ask"))
    assert tg.sent[-1]["text"] == messages.ASK_WHAT
