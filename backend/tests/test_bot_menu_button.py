from copy import deepcopy
import json
from types import SimpleNamespace

import httpx
import pytest

from app.bot import buttons, handlers, messages, setup_menu, store
from app.config import settings
from app.services import supabase, telegram
from app.services.storage import StorageError
from app.services.supabase import RuleError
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
            found = [r for r in rows if self._matches(r)]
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
                row.setdefault("needs_reply", False)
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
                {"id": "org-1", "tg_chat_id": 111, "contact_name": "Sophea", "org_name": "Run Club", "phone": "012345678"}
            ],
            "conversations": [{"organizer_id": "org-1", "step": "send_pdf", "data": {}, "quiet_until": None}],
            "requests": [
                {"id": "req-1", "organizer_id": "org-1", "name": "Night Run", "phone": "012345678", "status": "offered"}
            ],
            "offers": [
                {"id": "off-1", "request_id": "req-1", "amount": 4000, "includes": "Booth", "status": "open", "ends_at": "2027-01-02T16:59:00+00:00"}
            ],
            "info_requests": [
                {"id": 5, "request_id": "req-1", "question": "Stage?", "asked_at": "2026-12-26T08:00:00+00:00", "answered_at": None}
            ],
            "drafts": [],
            "messages": [{"id": 1, "organizer_id": "org-1", "request_id": "req-1", "offer_id": "off-1", "sender": "bot", "kind": "message", "body": "Offer", "tg_message_id": 99, "delivery": "sent"}],
            "bot_answers": [],
            "bot_questions": [],
            "proposal_files": [],
            "processing_jobs": [],
            "rules_versions": [{"version": 1, "cities": list(store.DEFAULT_CITIES), "event_types": list(store.DEFAULT_EVENT_TYPES)}],
            "settings": [{"id": 1, "contact_days": 3, "group_alerts": True, "max_proposals_per_day": 3, "max_wrong_files_per_day": 3}],
        }

    def table(self, name: str) -> FakeQuery:
        self.tables.setdefault(name, [])
        return FakeQuery(self, name)


class FakeTelegram:
    def __init__(self) -> None:
        self.next_id = 200
        self.sent: list[dict] = []
        self.removed: list[tuple[int, int]] = []
        self.fail_download: Exception | None = None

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
        if self.fail_download is not None:
            raise self.fail_download
        return b"%PDF-1.4"


def _labels(markup) -> list[str]:
    return [b["text"] for row in (markup or []) for b in row]


def _txt(text: str, msg_id: int = 1) -> dict:
    return {"update_id": msg_id, "message": {"message_id": msg_id, "chat": {"id": 111, "type": "private"}, "text": text}}


def _btn(data: str, msg_id: int = 10) -> dict:
    return {
        "update_id": msg_id + 100,
        "callback_query": {"id": f"cb-{msg_id}", "data": data, "message": {"message_id": msg_id, "chat": {"id": 111, "type": "private"}}},
    }


def _photo(msg_id: int = 2) -> dict:
    return {"update_id": msg_id, "message": {"message_id": msg_id, "chat": {"id": 111, "type": "private"}, "photo": [{"file_id": "p"}]}}


def _voice(msg_id: int = 3) -> dict:
    return {"update_id": msg_id, "message": {"message_id": msg_id, "chat": {"id": 111, "type": "private"}, "voice": {"file_id": "v"}}}


def _big_doc(msg_id: int = 4) -> dict:
    return {
        "update_id": msg_id,
        "message": {
            "message_id": msg_id,
            "chat": {"id": 111, "type": "private"},
            "document": {"file_id": "d", "file_name": "big.pdf", "mime_type": "application/pdf", "file_size": telegram.MAX_FILE_BYTES + 1},
        },
    }


@pytest.fixture
def env(monkeypatch):
    fake_db = FakeDB()
    fake_tg = FakeTelegram()
    counts = {"proposals": 0, "wrong": 0}
    monkeypatch.setattr(store, "db", lambda: fake_db)
    monkeypatch.setattr(supabase, "db", lambda: fake_db)
    monkeypatch.setattr(supabase, "files_today", lambda _oid: dict(counts))
    monkeypatch.setattr(telegram, "send_message", fake_tg.send_message)
    monkeypatch.setattr(telegram, "send_buttons", fake_tg.send_buttons)
    monkeypatch.setattr(telegram, "answer_callback", fake_tg.answer_callback)
    monkeypatch.setattr(telegram, "remove_buttons", fake_tg.remove_buttons)
    monkeypatch.setattr(telegram, "download_file", fake_tg.download_file)
    return fake_db, fake_tg, counts


def test_stop_and_refuse_replies_have_back_to_menu_and_keep_step(env):
    db, tg, counts = env
    cases = [
        (_photo(), messages.NOT_PDF),
        (_big_doc(), messages.TOO_BIG),
        (_voice(), messages.NO_VOICE),
        (_txt("សួស្តី"), messages.ENGLISH_ONLY),
    ]
    for update, expected in cases:
        handlers.handle(update)
        assert tg.sent[-1]["text"] == expected
        assert _labels(tg.sent[-1]["buttons"]) == [buttons.LABEL_BACK_TO_MENU]
        assert db.tables["conversations"][0]["step"] == "send_pdf"

    # CANT_READ on download error.
    tg.fail_download = TelegramError("network down")
    handlers.handle({"update_id": 5, "message": {"message_id": 5, "chat": {"id": 111, "type": "private"}, "document": {"file_id": "d1", "file_name": "a.pdf", "mime_type": "application/pdf", "file_size": 100}}})
    assert tg.sent[-1]["text"] == messages.CANT_READ
    assert _labels(tg.sent[-1]["buttons"]) == [buttons.LABEL_BACK_TO_MENU]

    # DAILY_LIMIT and WRONG_FILES_STOP.
    tg.fail_download = None
    counts["proposals"] = 3
    handlers.handle({"update_id": 6, "message": {"message_id": 6, "chat": {"id": 111, "type": "private"}, "document": {"file_id": "d2", "file_name": "a.pdf", "mime_type": "application/pdf", "file_size": 100}}})
    assert tg.sent[-1]["text"] == messages.DAILY_LIMIT.format(max=3)
    assert _labels(tg.sent[-1]["buttons"]) == [buttons.LABEL_BACK_TO_MENU]

    counts["wrong"] = 3
    handlers.handle({"update_id": 7, "message": {"message_id": 7, "chat": {"id": 111, "type": "private"}, "document": {"file_id": "d3", "file_name": "a.pdf", "mime_type": "application/pdf", "file_size": 100}}})
    assert tg.sent[-1]["text"] == messages.WRONG_FILES_STOP
    assert _labels(tg.sent[-1]["buttons"]) == [buttons.LABEL_BACK_TO_MENU]

    # STILL_READING.
    db.tables["conversations"][0].update(step="reading", data={"reading_file_id": "f-1"})
    handlers.handle(_txt("hello?"))
    assert tg.sent[-1]["text"] == messages.STILL_READING
    assert _labels(tg.sent[-1]["buttons"]) == [buttons.LABEL_BACK_TO_MENU]
    assert db.tables["conversations"][0]["step"] == "reading"


def test_only_last_message_has_buttons_in_every_step(env):
    db, tg, _ = env
    steps = [
        ("answer", {"answer": {"info_id": 5, "question_message_id": 50}}, [buttons.LABEL_BACK_TO_MENU]),
        ("counter", {"counter": {"offer_id": "off-1", "amount": None, "includes": None, "check_message_id": None, "offer_message_id": 99}}, [buttons.LABEL_KEEP_OFFER]),
        ("contact", {}, [buttons.LABEL_BACK_TO_MENU]),
        ("draft_missing", {"last_missing": ["venue"]}, [buttons.LABEL_BACK_TO_MENU]),
        ("draft_edit", {"edit_field": "venue"}, [buttons.LABEL_BACK_TO_MENU]),
    ]
    db.tables["drafts"].append(
        {"id": "d-1", "organizer_id": "org-1", "file_id": "f-1", "status": "open", "missing": ["venue"], "fields": {"name": "Run", "event_type": "Sports", "city": "Phnom Penh", "event_date": "2027-03-14", "venue": None, "people": 1000, "support_amount": 3000, "support_note": "", "packages": []}}
    )
    for step, data, expected_last_buttons in steps:
        if step == "contact":
            db.tables["organizers"][0]["phone"] = None
        else:
            db.tables["organizers"][0]["phone"] = "012345678"
        db.tables["conversations"][0].update(step=step, data=deepcopy(data))

        for update in (_photo(), _big_doc(), _voice(), _txt("សួស្តី")):
            tg.sent.clear()
            handlers.handle(update)
            assert len(tg.sent) == 2
            assert tg.sent[0]["buttons"] is None
            assert _labels(tg.sent[1]["buttons"]) == expected_last_buttons


def test_offer_no_budget_keeps_offer_buttons_and_has_back_to_menu(env, monkeypatch):
    db, tg, _ = env
    monkeypatch.setattr(supabase, "accept_offer", lambda oid, cid: (_ for _ in ()).throw(RuleError("over_budget")))
    handlers.handle(_btn(f"{buttons.OFFER_ACCEPT_PREFIX}off-1", msg_id=99))
    assert tg.sent[-1]["text"] == messages.OFFER_NO_BUDGET
    assert _labels(tg.sent[-1]["buttons"]) == [buttons.LABEL_BACK_TO_MENU]
    assert (111, 99) not in tg.removed


def test_answer_ask_and_counter_prompts_have_exit_buttons_and_draft_follow_up_has_buttons_last(env, monkeypatch):
    db, tg, _ = env
    # ANSWER_ASK has Back to menu.
    handlers.handle(_btn("info:answer:5", msg_id=50))
    assert tg.sent[-1]["text"] == messages.ANSWER_ASK
    assert _labels(tg.sent[-1]["buttons"]) == [buttons.LABEL_BACK_TO_MENU]

    # COUNTER_ASK, COUNTER_AMOUNT, COUNTER_INCLUDES have Keep the offer.
    handlers.handle(_btn(f"{buttons.OFFER_COUNTER_PREFIX}off-1", msg_id=99))
    assert _labels(tg.sent[-1]["buttons"]) == [buttons.LABEL_KEEP_OFFER]
    handlers.handle(_txt("5000"))
    assert tg.sent[-1]["text"] == messages.COUNTER_INCLUDES
    assert _labels(tg.sent[-1]["buttons"]) == [buttons.LABEL_KEEP_OFFER]

    # OFFER_KEPT with NO draft has Back to menu; WITH open draft has no button on first message.
    handlers.handle(_btn(f"{buttons.OFFER_KEEP_PREFIX}off-1", msg_id=101))
    assert _labels(tg.sent[-1]["buttons"]) == [buttons.LABEL_BACK_TO_MENU]

    db.tables["drafts"].append({"id": "d-1", "organizer_id": "org-1", "status": "open", "fields": {"name": "Run"}})
    tg.sent.clear()
    handlers.handle(_btn(f"{buttons.OFFER_KEEP_PREFIX}off-1", msg_id=102))
    assert tg.sent[0]["buttons"] is None
    assert buttons.LABEL_CONTINUE in _labels(tg.sent[1]["buttons"])


def test_menu_words_without_slash_open_menu_only_at_menu_or_send_pdf(env):
    db, tg, _ = env
    for step in ("menu", "send_pdf"):
        for word in ("menu", "Start!", "help"):
            db.tables["conversations"][0].update(step=step, data={})
            handlers.handle(_txt(word))
            assert tg.sent[-1]["text"] == messages.MENU
            assert db.tables["conversations"][0]["step"] == "menu"

    # In contact form, "help" is treated as a normal answer (not opening menu).
    db.tables["organizers"][0].update(contact_name=None, org_name=None, phone=None)
    db.tables["conversations"][0].update(step="contact", data={})
    handlers.handle(_txt("Help"))
    assert db.tables["organizers"][0]["contact_name"] == "Help"
    assert db.tables["conversations"][0]["step"] == "contact"


def test_set_menu_button_and_setup_menu_script(monkeypatch, capsys):
    fake_token = "12345:SETUP_SECRET_TOKEN"
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", fake_token)
    settings.cache_clear()
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append((request.url.path, json.loads(request.content)))
        return httpx.Response(200, json={"ok": True, "result": True})

    telegram._transport = httpx.MockTransport(handler)
    try:
        assert setup_menu.main() == 0
    finally:
        telegram._transport = None
        settings.cache_clear()

    assert len(calls) == 2
    assert calls[0][0].endswith("/setMyCommands")
    assert calls[0][1] == {
        "commands": [{"command": "menu", "description": "Open the menu"}],
        "scope": {"type": "all_private_chats"},
    }
    assert calls[1][0].endswith("/setChatMenuButton")
    assert calls[1][1] == {"menu_button": {"type": "commands"}}
    assert capsys.readouterr().out.strip() == "Menu button is on"

    # Failure never prints the token.
    monkeypatch.setattr(telegram, "set_menu_button", lambda: (_ for _ in ()).throw(TelegramError("bad token")))
    assert setup_menu.main() == 1
    out = capsys.readouterr().out
    assert fake_token not in out
    assert "Could not turn on menu button" in out
