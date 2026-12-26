from copy import deepcopy
import hashlib
import logging
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest

from app.bot import after_read, buttons, handlers, messages, store
from app.services import limits, storage, supabase, telegram
from app.services.storage import StorageError
from app.services.telegram import FileTooLargeError, TelegramError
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

    def filter(self, column: str, operator: str, value: object) -> "FakeQuery":
        validate_column(self.table, column)
        self._filters.append((column, operator, value))
        return self

    def is_(self, column: str, _value: object) -> "FakeQuery":
        validate_column(self.table, column)
        self._filters.append((column, "is", "null"))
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
        return True

    def execute(self) -> SimpleNamespace:
        if self.db.fail_insert_table == self.table and self._op == "insert":
            raise RuntimeError(f"insert failed on {self.table}")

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
                self.db.next_id += 1
                row["id"] = self.db.next_id
                row.setdefault("delivery", "sent")
                row.setdefault("tg_message_id", None)
            elif self.table == "processing_jobs":
                self.db.next_id += 1
                row["id"] = self.db.next_id
                row.setdefault("state", "waiting")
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
    def __init__(self, max_proposals: int = 3, max_wrong: int = 3) -> None:
        self.next_id = 0
        self.fail_insert_table: str | None = None
        self.tables: dict[str, list[dict]] = {
            "organizers": [],
            "conversations": [],
            "messages": [],
            "requests": [],
            "proposal_files": [],
            "processing_jobs": [],
            "settings": [
                {
                    "id": 1,
                    "max_proposals_per_day": max_proposals,
                    "max_wrong_files_per_day": max_wrong,
                }
            ],
        }

    def table(self, name: str) -> FakeQuery:
        self.tables.setdefault(name, [])
        return FakeQuery(self, name)


class FakeTelegram:
    def __init__(self) -> None:
        self.next_id = 500
        self.sent: list[dict] = []
        self.downloads: list[str] = []
        self.file_bytes = b"%PDF-1.4 sample proposal"
        self.fail_download: Exception | None = None
        self.fail_send: Exception | None = None

    def send_message(self, chat_id: int, text: str) -> int:
        if self.fail_send is not None:
            raise self.fail_send
        self.next_id += 1
        self.sent.append({"chat_id": chat_id, "text": text, "buttons": None})
        return self.next_id

    def send_buttons(self, chat_id: int, text: str, buttons_markup) -> int:
        if self.fail_send is not None:
            raise self.fail_send
        self.next_id += 1
        self.sent.append({"chat_id": chat_id, "text": text, "buttons": buttons_markup})
        return self.next_id

    def answer_callback(self, callback_query_id: str, text: str | None = None) -> None:
        return None

    def remove_buttons(self, chat_id: int, message_id: int) -> None:
        return None

    def download_file(self, file_id: str) -> bytes:
        self.downloads.append(file_id)
        if self.fail_download is not None:
            raise self.fail_download
        return self.file_bytes


class FakeStorage:
    def __init__(self) -> None:
        self.saved: dict[str, bytes] = {}
        self.fail_save: Exception | None = None

    def save_pdf(self, organizer_id: str, file_id: str, data: bytes) -> str:
        if self.fail_save is not None:
            raise self.fail_save
        key = f"proposals/{organizer_id}/{file_id}.pdf"
        self.saved[key] = data
        return key


def _doc_update(
    chat_id: int,
    *,
    file_id: str = "tg-file-1",
    file_name: str = "event.pdf",
    mime_type: str = "application/pdf",
    file_size: int = 1024,
    msg_id: int = 1,
) -> dict:
    return {
        "update_id": msg_id,
        "message": {
            "message_id": msg_id,
            "chat": {"id": chat_id, "type": "private"},
            "document": {
                "file_id": file_id,
                "file_name": file_name,
                "mime_type": mime_type,
                "file_size": file_size,
            },
        },
    }


def _text_update(chat_id: int, text: str, msg_id: int = 10) -> dict:
    return {
        "update_id": msg_id,
        "message": {
            "message_id": msg_id,
            "chat": {"id": chat_id, "type": "private"},
            "text": text,
        },
    }


def _btn_update(chat_id: int, data: str, msg_id: int = 20, cb_id: str = "cb-1") -> dict:
    return {
        "update_id": msg_id + 100,
        "callback_query": {
            "id": cb_id,
            "data": data,
            "message": {"message_id": msg_id, "chat": {"id": chat_id, "type": "private"}},
        },
    }


def _button_labels(markup) -> list[str]:
    return [btn["text"] for row in markup for btn in row]


def _make_ready_organizer(db: FakeDB, chat_id: int = 101) -> dict:
    org = store.get_or_create_organizer(chat_id)
    store.update_organizer_contact(
        org["id"],
        {"contact_name": "Sophea", "org_name": "Campus Club", "phone": "012345678"},
    )
    return store.get_or_create_organizer(chat_id)


@pytest.fixture
def env(monkeypatch):
    fake_db = FakeDB(max_proposals=3, max_wrong=3)
    fake_tg = FakeTelegram()
    fake_storage = FakeStorage()
    counts = {"proposals": 0, "wrong": 0}

    monkeypatch.setattr(store, "db", lambda: fake_db)
    monkeypatch.setattr(supabase, "db", lambda: fake_db)
    monkeypatch.setattr(supabase, "files_today", lambda organizer_id: dict(counts))
    monkeypatch.setattr(telegram, "send_message", fake_tg.send_message)
    monkeypatch.setattr(telegram, "send_buttons", fake_tg.send_buttons)
    monkeypatch.setattr(telegram, "answer_callback", fake_tg.answer_callback)
    monkeypatch.setattr(telegram, "remove_buttons", fake_tg.remove_buttons)
    monkeypatch.setattr(telegram, "download_file", fake_tg.download_file)
    monkeypatch.setattr(storage, "save_pdf", fake_storage.save_pdf)
    return fake_db, fake_tg, fake_storage, counts


def test_file_without_contact_asks_contact_first(env):
    db, tg, st, _ = env
    handlers.handle(_doc_update(101))

    assert tg.sent[-1]["text"] == messages.CONTACT
    assert db.tables["conversations"][0]["step"] == "contact"
    assert tg.downloads == []
    assert st.saved == {}


def test_rejects_photo_wrong_type_and_oversize_before_download(env):
    db, tg, st, _ = env
    _make_ready_organizer(db)

    handlers.handle(
        {
            "update_id": 1,
            "message": {
                "message_id": 1,
                "chat": {"id": 101, "type": "private"},
                "photo": [{"file_id": "p1"}],
            },
        }
    )
    assert tg.sent[-1]["text"] == messages.NOT_PDF

    handlers.handle(_doc_update(101, file_name="notes.docx", mime_type="application/msword", msg_id=2))
    assert tg.sent[-1]["text"] == messages.NOT_PDF

    handlers.handle(_doc_update(101, file_size=telegram.MAX_FILE_BYTES + 1, msg_id=3))
    assert tg.sent[-1]["text"] == messages.TOO_BIG

    handlers.handle(
        {
            "update_id": 4,
            "message": {
                "message_id": 4,
                "chat": {"id": 101, "type": "private"},
                "voice": {"file_id": "v1"},
            },
        }
    )
    assert tg.sent[-1]["text"] == messages.NO_VOICE

    assert tg.downloads == []
    assert st.saved == {}


def test_limits_checked_before_download(env):
    db, tg, _, counts = env
    _make_ready_organizer(db)

    counts["wrong"] = 3
    handlers.handle(_doc_update(101, msg_id=1))
    assert tg.sent[-1]["text"] == messages.WRONG_FILES_STOP
    assert tg.downloads == []

    counts["wrong"] = 0
    counts["proposals"] = 3
    handlers.handle(_doc_update(101, msg_id=2))
    assert tg.sent[-1]["text"] == messages.DAILY_LIMIT.format(max=3)
    assert tg.downloads == []


def test_fake_pdf_named_x_pdf_is_rejected_after_download(env):
    db, tg, st, _ = env
    _make_ready_organizer(db)
    tg.file_bytes = b"not actually a pdf"

    handlers.handle(_doc_update(101, file_name="x.pdf"))

    assert tg.downloads == ["tg-file-1"]
    assert tg.sent[-1]["text"] == messages.NOT_PDF
    assert st.saved == {}
    assert db.tables["proposal_files"] == []
    assert db.tables["processing_jobs"] == []


def test_wrong_mime_type_with_pdf_extension_is_accepted(env):
    db, tg, st, _ = env
    org = _make_ready_organizer(db)

    handlers.handle(_doc_update(101, file_name="../../my event.pdf", mime_type="application/octet-stream"))

    assert tg.sent[-1]["text"] == messages.READING
    assert len(db.tables["proposal_files"]) == 1
    pf = db.tables["proposal_files"][0]
    UUID(pf["id"])
    assert pf["r2_key"] == f"proposals/{org['id']}/{pf['id']}.pdf"
    assert pf["file_name"] == "../../my event.pdf"
    assert pf["bytes"] == len(tg.file_bytes)
    assert pf["sha256"] == hashlib.sha256(tg.file_bytes).hexdigest()
    assert pf["state"] == "waiting"
    assert pf["r2_key"] in st.saved

    job = db.tables["processing_jobs"][0]
    assert job["kind"] == "read_proposal"
    assert job["unique_key"] == f"read_proposal:{pf['id']}"
    assert job["input"] == {"file_id": pf["id"]}

    conv = db.tables["conversations"][0]
    assert conv["step"] == "reading"
    assert conv["data"]["reading_file_id"] == pf["id"]


def test_second_message_while_reading_and_menu_keeps_reading_file_id(env):
    db, tg, st, _ = env
    _make_ready_organizer(db)

    handlers.handle(_doc_update(101, msg_id=1))
    first_file_id = db.tables["conversations"][0]["data"]["reading_file_id"]

    # Plain message while reading.
    handlers.handle(_text_update(101, "hello?", msg_id=2))
    assert tg.sent[-1]["text"] == messages.STILL_READING

    # Another file while reading.
    handlers.handle(_doc_update(101, file_id="tg-file-2", msg_id=3))
    assert tg.sent[-1]["text"] == messages.STILL_READING
    assert len(st.saved) == 1

    # /menu still works and keeps reading_file_id.
    handlers.handle(_text_update(101, "/menu", msg_id=4))
    assert tg.sent[-1]["text"] == messages.MENU
    assert db.tables["conversations"][0]["step"] == "menu"
    assert db.tables["conversations"][0]["data"]["reading_file_id"] == first_file_id

    # Tapping Send a proposal while reading_file_id is set returns STILL_READING.
    handlers.handle(_btn_update(101, buttons.MENU_SEND, msg_id=5))
    assert tg.sent[-1]["text"] == messages.STILL_READING
    assert db.tables["conversations"][0]["data"]["reading_file_id"] == first_file_id

    # Other menu buttons still work.
    handlers.handle(_btn_update(101, buttons.MENU_ASK, msg_id=6, cb_id="cb-ask"))
    assert tg.sent[-1]["text"] == messages.ASK_WHAT

    # Result arrives later and preserves step="menu" (does not overwrite it).
    db.tables["proposal_files"][0]["state"] = "failed"
    after_read.after_read(first_file_id)
    assert tg.sent[-1]["text"] == messages.CANT_READ
    assert db.tables["conversations"][0]["step"] == "menu"
    assert "reading_file_id" not in db.tables["conversations"][0]["data"]


def test_concurrent_pdf_loses_conditional_claim_and_is_not_saved(env, monkeypatch):
    db, tg, st, _ = env
    _make_ready_organizer(db)

    monkeypatch.setattr(store, "try_set_reading_state", lambda organizer_id, file_id, media_group_id=None: False)
    handlers.handle(_doc_update(101, file_id="tg-race"))

    assert tg.sent[-1]["text"] == messages.STILL_READING
    assert st.saved == {}
    assert db.tables["proposal_files"] == []
    assert db.tables["processing_jobs"] == []


def test_download_and_save_failures_never_leave_reading(env):
    db, tg, st, _ = env
    _make_ready_organizer(db)

    tg.fail_download = FileTooLargeError("too big", error_code=400)
    handlers.handle(_doc_update(101, msg_id=1))
    assert tg.sent[-1]["text"] == messages.TOO_BIG
    assert db.tables["conversations"][0]["step"] != "reading"

    tg.fail_download = TelegramError("network down")
    handlers.handle(_doc_update(101, msg_id=2))
    assert tg.sent[-1]["text"] == messages.CANT_READ
    assert db.tables["conversations"][0]["step"] != "reading"

    tg.fail_download = None
    st.fail_save = StorageError("R2 down")
    handlers.handle(_doc_update(101, msg_id=3))
    assert tg.sent[-1]["text"] == messages.CANT_READ
    assert db.tables["conversations"][0]["step"] == "menu"
    assert "reading_file_id" not in db.tables["conversations"][0]["data"]


def test_job_insert_failure_marks_file_failed_and_clears_reading(env):
    db, tg, _, _ = env
    _make_ready_organizer(db)
    db.fail_insert_table = "processing_jobs"

    handlers.handle(_doc_update(101))

    assert tg.sent[-1]["text"] == messages.CANT_READ
    assert db.tables["proposal_files"][0]["state"] == "failed"
    assert db.tables["conversations"][0]["step"] == "menu"
    assert "reading_file_id" not in db.tables["conversations"][0]["data"]


def test_reading_send_failure_keeps_state_and_logs(env, caplog):
    db, tg, _, _ = env
    _make_ready_organizer(db)
    tg.fail_send = TelegramError("temporary outage", error_code=500)

    with caplog.at_level(logging.WARNING):
        handlers.handle(_doc_update(101))

    assert len(db.tables["processing_jobs"]) == 1
    assert db.tables["proposal_files"][0]["state"] == "waiting"
    assert db.tables["conversations"][0]["step"] == "reading"
    assert "reading_file_id" in db.tables["conversations"][0]["data"]
    assert db.tables["messages"][-1]["delivery"] == "failed"
    assert "READING" in caplog.text
    assert "Sophea" not in caplog.text
    assert "012345678" not in caplog.text


def test_after_read_outcomes_and_called_twice(env, monkeypatch):
    db, tg, _, counts = env
    org = _make_ready_organizer(db)

    def seed_file(state: str, ai_result: dict | None = None) -> str:
        fid = str(uuid4())
        db.tables["proposal_files"].append(
            {
                "id": fid,
                "organizer_id": org["id"],
                "r2_key": f"proposals/{org['id']}/{fid}.pdf",
                "file_name": "p.pdf",
                "bytes": 100,
                "sha256": "abc",
                "state": state,
                "ai_result": ai_result,
            }
        )
        assert store.try_set_reading_state(org["id"], fid)
        return fid

    # failed -> CANT_READ with both buttons; calling twice sends only once.
    fid_failed = seed_file("failed")
    after_read.after_read(fid_failed)
    after_read.after_read(fid_failed)
    assert len(tg.sent) == 1
    assert tg.sent[0]["text"] == messages.CANT_READ
    assert _button_labels(tg.sent[0]["buttons"]) == [
        buttons.LABEL_UPLOAD_ANOTHER,
        buttons.LABEL_BACK_TO_MENU,
    ]
    assert db.tables["conversations"][0]["step"] == "menu"

    # not_proposal (under limit) -> NOT_PROPOSAL with both buttons.
    tg.sent.clear()
    counts["wrong"] = 1
    fid_not = seed_file("not_proposal", {"is_proposal": False, "is_single_event": True})
    after_read.after_read(fid_not)
    assert len(tg.sent) == 1
    assert tg.sent[0]["text"] == messages.NOT_PROPOSAL
    assert _button_labels(tg.sent[0]["buttons"]) == [
        buttons.LABEL_UPLOAD_ANOTHER,
        buttons.LABEL_BACK_TO_MENU,
    ]

    # not_proposal (long deal, last wrong file today) -> TWO messages.
    tg.sent.clear()
    counts["wrong"] = 3
    fid_long = seed_file("not_proposal", {"is_proposal": True, "is_single_event": False})
    after_read.after_read(fid_long)
    assert len(tg.sent) == 2
    assert tg.sent[0]["text"] == messages.NOT_ONE_EVENT
    assert tg.sent[0]["buttons"] is None
    assert tg.sent[1]["text"] == messages.WRONG_FILES_STOP
    assert _button_labels(tg.sent[1]["buttons"]) == [buttons.LABEL_BACK_TO_MENU]

    # proposal -> calls TODO stub.
    called = []
    monkeypatch.setattr(after_read, "_on_proposal_ready", lambda oid, cid, row: called.append(row["id"]))
    fid_ok = seed_file("proposal", {"is_proposal": True, "is_single_event": True})
    # Move step away from reading to confirm after_read preserves it.
    store.set_step(org["id"], "contact")
    after_read.after_read(fid_ok)
    assert called == [fid_ok]
    assert db.tables["conversations"][0]["step"] == "contact"
