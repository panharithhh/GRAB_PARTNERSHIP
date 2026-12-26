from copy import deepcopy
import datetime
import logging
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.bot import after_read, buttons, draft_flow, handlers, messages, store
from app.services import storage, supabase, telegram
from tests.fakedb import get_table_schema, parse_select_columns, project_row, validate_column, validate_write_row

FIXED_TODAY = datetime.date(2026, 12, 26)
VALID_PDF = b"%PDF-1.4 fake proposal content"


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

    def filter(self, column: str, operator: str, value: object) -> "FakeQuery":
        validate_column(self.table, column)
        self._filters.append((column, operator, value))
        return self

    def gte(self, column: str, value: object) -> "FakeQuery":
        validate_column(self.table, column)
        self._filters.append((column, "gte", value))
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
        return True

    def execute(self) -> SimpleNamespace:
        rows = self.db.tables.setdefault(self.table, [])
        if self._op == "select":
            found = [r for r in rows if self._matches(r)]
            for col, desc in reversed(self._sort):
                found = sorted(
                    found,
                    key=lambda r: r.get(col) if r.get(col) is not None else "",
                    reverse=desc,
                )
            if self._limit is not None:
                found = found[: self._limit]
            return SimpleNamespace(data=[project_row(r, self._selected_cols) for r in found])

        if self._op == "insert":
            if self.table == "processing_jobs" and self.db.fail_job_insert:
                raise RuntimeError("job insert failed")
            validate_write_row(self.table, self._payload, is_insert=True)
            row = deepcopy(self._payload)
            if self.table in ("messages", "processing_jobs"):
                self.db.next_id += 1
                row["id"] = self.db.next_id
            if self.table == "proposal_files":
                self.db.next_time += 1
                row.setdefault("created_at", f"2026-12-26T10:00:{self.db.next_time:02d}+00:00")
            if self.table == "messages":
                row.setdefault("delivery", "sent")
                row.setdefault("tg_message_id", None)
                row.setdefault("needs_reply", False)
            if self.table == "processing_jobs":
                unique_key = row.get("unique_key")
                if unique_key and any(r.get("unique_key") == unique_key for r in rows):
                    raise RuntimeError("duplicate unique_key")
                self.db.events.append("job_insert")
            rows.append(row)
            return SimpleNamespace(data=[deepcopy(row)])

        if self._op == "update":
            validate_write_row(self.table, self._payload, is_insert=False)
            updated = []
            for row in rows:
                if self._matches(row):
                    if self.table == "drafts" and self._payload.get("status") == "dropped":
                        self.db.events.append("drop_draft")
                    elif self.table == "drafts" and self._payload.get("status") == "open":
                        self.db.events.append("reopen_draft")
                    row.update(deepcopy(self._payload))
                    updated.append(deepcopy(row))
            return SimpleNamespace(data=updated)

        if self._op == "upsert":
            if self.table == "processing_jobs" and self.db.fail_job_insert:
                raise RuntimeError("job upsert failed")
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
                row.setdefault("contact_name", None)
                row.setdefault("org_name", None)
                row.setdefault("phone", None)
            elif self.table == "conversations":
                row.setdefault("step", "menu")
                row.setdefault("data", {})
                row.setdefault("quiet_until", None)
            elif self.table == "processing_jobs":
                self.db.next_id += 1
                row["id"] = self.db.next_id
            rows.append(row)
            return SimpleNamespace(data=[deepcopy(row)])

        raise AssertionError(f"Unsupported op {self._op}")


class FakeDB:
    def __init__(self, *, max_proposals: int = 3, max_wrong: int = 3) -> None:
        self.next_id = 0
        self.next_time = 0
        self.fail_job_insert = False
        self.events: list[str] = []
        self.tables: dict[str, list[dict]] = {
            "organizers": [],
            "conversations": [],
            "messages": [],
            "proposal_files": [],
            "processing_jobs": [],
            "drafts": [],
            "requests": [],
            "rules_versions": [],
            "settings": [
                {
                    "id": 1,
                    "max_proposals_per_day": max_proposals,
                    "max_wrong_files_per_day": max_wrong,
                    "contact_days": 3,
                    "group_alerts": True,
                }
            ],
        }

    def table(self, name: str) -> FakeQuery:
        return FakeQuery(self, name)


class FakeTelegram:
    def __init__(self, files: dict[str, bytes] | None = None) -> None:
        self.next_msg_id = 100
        self.sent: list[dict] = []
        self.removed_buttons: list[tuple[int, int]] = []
        self.answered_callbacks: list[str] = []
        self.downloaded: list[str] = []
        self.files = files or {}

    def send_message(self, chat_id: int, text: str) -> int:
        self.next_msg_id += 1
        self.sent.append({"chat_id": chat_id, "text": text, "buttons": None, "msg_id": self.next_msg_id})
        return self.next_msg_id

    def send_buttons(self, chat_id: int, text: str, reply_markup: list[list[dict[str, str]]]) -> int:
        self.next_msg_id += 1
        self.sent.append({"chat_id": chat_id, "text": text, "buttons": reply_markup, "msg_id": self.next_msg_id})
        return self.next_msg_id

    def remove_buttons(self, chat_id: int, message_id: int) -> None:
        self.removed_buttons.append((chat_id, message_id))

    def answer_callback(self, callback_query_id: str) -> None:
        self.answered_callbacks.append(callback_query_id)

    def download_file(self, file_id: str) -> bytes:
        self.downloaded.append(file_id)
        return self.files.get(file_id, VALID_PDF)


class FakeStorage:
    def __init__(self, events: list[str] | None = None) -> None:
        self.saved: dict[str, bytes] = {}
        self.events = events

    def save_pdf(self, organizer_id: str, file_id: str, data: bytes) -> str:
        if self.events is not None:
            self.events.append("save_pdf")
        key = f"proposals/{organizer_id}/{file_id}.pdf"
        self.saved[key] = data
        return key


def _wire_env(monkeypatch, *, max_proposals: int = 3, max_wrong: int = 3):
    fake_db = FakeDB(max_proposals=max_proposals, max_wrong=max_wrong)
    fake_tg = FakeTelegram()
    fake_storage = FakeStorage(events=fake_db.events)

    def fake_files_today(organizer_id: str) -> dict[str, int]:
        rows = [r for r in fake_db.tables["proposal_files"] if r["organizer_id"] == organizer_id]
        wrong = sum(1 for r in rows if r["state"] == "not_proposal")
        proposals = sum(1 for r in rows if r["state"] in ("waiting", "proposal"))
        return {"wrong": wrong, "proposals": proposals}

    monkeypatch.setattr(supabase, "db", lambda: fake_db)
    monkeypatch.setattr(store, "db", lambda: fake_db)
    monkeypatch.setattr(supabase, "files_today", fake_files_today)
    monkeypatch.setattr(telegram, "send_message", fake_tg.send_message)
    monkeypatch.setattr(telegram, "send_buttons", fake_tg.send_buttons)
    monkeypatch.setattr(telegram, "remove_buttons", fake_tg.remove_buttons)
    monkeypatch.setattr(telegram, "answer_callback", fake_tg.answer_callback)
    monkeypatch.setattr(telegram, "download_file", fake_tg.download_file)
    monkeypatch.setattr(storage, "save_pdf", fake_storage.save_pdf)
    monkeypatch.setattr("app.bot.parse_answers.today_cambodia", lambda: FIXED_TODAY)
    return fake_db, fake_tg, fake_storage


def _seed_organizer(fake_db: FakeDB, chat_id: int = 111, *, with_contact: bool = True) -> dict:
    org = {
        "id": str(uuid4()),
        "tg_chat_id": chat_id,
        "contact_name": "Sophea" if with_contact else None,
        "org_name": "Night Run Org" if with_contact else None,
        "phone": "012345678" if with_contact else None,
    }
    fake_db.tables["organizers"].append(org)
    fake_db.tables["conversations"].append(
        {"organizer_id": org["id"], "step": "menu", "data": {}, "quiet_until": None}
    )
    return org


def _complete_fields() -> dict:
    return {
        "name": "Night Run",
        "event_type": "Sports",
        "city": "Phnom Penh",
        "event_date": "2027-03-14",
        "venue": "Koh Pich",
        "people": 1200,
        "support_amount": 5000,
        "support_note": "",
        "packages": [],
    }


def _seed_draft(fake_db: FakeDB, org_id: str, *, fields: dict | None = None, step: str = "draft_summary") -> dict:
    file_id = str(uuid4())
    fake_db.tables["proposal_files"].append(
        {
            "id": file_id,
            "organizer_id": org_id,
            "r2_key": f"proposals/{org_id}/{file_id}.pdf",
            "file_name": "first.pdf",
            "bytes": len(VALID_PDF),
            "sha256": "abc",
            "state": "proposal",
            "created_at": "2026-12-26T09:00:00+00:00",
        }
    )
    draft = {
        "id": str(uuid4()),
        "organizer_id": org_id,
        "file_id": file_id,
        "fields": fields if fields is not None else _complete_fields(),
        "missing": [],
        "status": "open",
    }
    fake_db.tables["drafts"].append(draft)
    conv = next(c for c in fake_db.tables["conversations"] if c["organizer_id"] == org_id)
    conv["step"] = step
    conv["data"] = {"summary_message_id": 50} if step == "draft_summary" else {}
    return draft


def _doc_update(
    chat_id: int,
    file_name: str,
    tg_file_id: str,
    *,
    media_group_id: str | None = None,
    file_size: int = 1024,
    mime_type: str = "application/pdf",
    msg_id: int = 10,
) -> dict:
    msg: dict = {
        "message_id": msg_id,
        "chat": {"id": chat_id, "type": "private"},
        "document": {
            "file_id": tg_file_id,
            "file_name": file_name,
            "file_size": file_size,
            "mime_type": mime_type,
        },
    }
    if media_group_id is not None:
        msg["media_group_id"] = media_group_id
    return {"message": msg}


def _cb_update(chat_id: int, data: str, *, msg_id: int = 50, cb_id: str = "cb1") -> dict:
    return {
        "callback_query": {
            "id": cb_id,
            "data": data,
            "message": {"message_id": msg_id, "chat": {"id": chat_id, "type": "private"}},
        }
    }


def _button_labels(entry: dict) -> list[str]:
    if not entry["buttons"]:
        return []
    return [btn["text"] for row in entry["buttons"] for btn in row]


def _button_callbacks(entry: dict) -> list[str]:
    if not entry["buttons"]:
        return []
    return [btn["callback_data"] for row in entry["buttons"] for btn in row]


def test_list_queued_files_excludes_reading_file_and_started_jobs_oldest_first(monkeypatch):
    fake_db, _, _ = _wire_env(monkeypatch)
    org = _seed_organizer(fake_db)
    f_reading = str(uuid4())
    f_started = str(uuid4())
    f_old = str(uuid4())
    f_new = str(uuid4())
    fake_db.tables["proposal_files"].extend(
        [
            {
                "id": f_reading,
                "organizer_id": org["id"],
                "r2_key": f"proposals/{org['id']}/{f_reading}.pdf",
                "file_name": "reading.pdf",
                "bytes": 10,
                "sha256": "a",
                "state": "waiting",
                "created_at": "2026-12-26T08:00:00+00:00",
            },
            {
                "id": f_new,
                "organizer_id": org["id"],
                "r2_key": f"proposals/{org['id']}/{f_new}.pdf",
                "file_name": "new.pdf",
                "bytes": 10,
                "sha256": "b",
                "state": "waiting",
                "created_at": "2026-12-26T08:03:00+00:00",
            },
            {
                "id": f_started,
                "organizer_id": org["id"],
                "r2_key": f"proposals/{org['id']}/{f_started}.pdf",
                "file_name": "started.pdf",
                "bytes": 10,
                "sha256": "c",
                "state": "waiting",
                "created_at": "2026-12-26T08:01:00+00:00",
            },
            {
                "id": f_old,
                "organizer_id": org["id"],
                "r2_key": f"proposals/{org['id']}/{f_old}.pdf",
                "file_name": "old.pdf",
                "bytes": 10,
                "sha256": "d",
                "state": "waiting",
                "created_at": "2026-12-26T08:02:00+00:00",
            },
        ]
    )
    fake_db.tables["processing_jobs"].append(
        {"id": 1, "kind": "read_proposal", "unique_key": f"read_proposal:{f_started}", "input": {"file_id": f_started}}
    )
    conv = fake_db.tables["conversations"][0]
    conv["data"] = {"reading_file_id": f_reading}

    queued = store.list_queued_files(org["id"])
    assert [r["file_name"] for r in queued] == ["old.pdf", "new.pdf"]


def test_three_pdfs_in_media_group_reads_first_queues_rest_and_sends_one_by_one_once(monkeypatch):
    fake_db, fake_tg, fake_storage = _wire_env(monkeypatch, max_proposals=5)
    org = _seed_organizer(fake_db)

    handlers.handle(_doc_update(111, "one.pdf", "tg1", media_group_id="grp-1", msg_id=1))
    handlers.handle(_doc_update(111, "two.pdf", "tg2", media_group_id="grp-1", msg_id=2))
    handlers.handle(_doc_update(111, "three.pdf", "tg3", media_group_id="grp-1", msg_id=3))

    assert len(fake_storage.saved) == 3
    assert len(fake_db.tables["proposal_files"]) == 3
    assert len(fake_db.tables["processing_jobs"]) == 1
    assert [m["text"] for m in fake_tg.sent] == [messages.READING, messages.ONE_BY_ONE]
    assert _button_labels(fake_tg.sent[1]) == [buttons.LABEL_BACK_TO_MENU]
    queued = store.list_queued_files(org["id"])
    assert [r["file_name"] for r in queued] == ["two.pdf", "three.pdf"]


def test_daily_limit_in_middle_of_media_group_sends_file_tomorrow(monkeypatch):
    fake_db, fake_tg, _ = _wire_env(monkeypatch, max_proposals=2)
    org = _seed_organizer(fake_db)

    handlers.handle(_doc_update(111, "one.pdf", "tg1", media_group_id="grp-lim", msg_id=1))
    handlers.handle(_doc_update(111, "two.pdf", "tg2", media_group_id="grp-lim", msg_id=2))
    handlers.handle(_doc_update(111, "three.pdf", "tg3", media_group_id="grp-lim", msg_id=3))

    assert len(fake_db.tables["processing_jobs"]) == 1
    assert [r["file_name"] for r in store.list_queued_files(org["id"])] == ["two.pdf"]
    assert any(
        m["text"] == messages.DAILY_LIMIT.format(max=2) for m in fake_tg.sent
    ) or any(
        m["text"] == messages.FILE_TOMORROW.format(max=2, file="three.pdf") for m in fake_tg.sent
    )


def test_post_insert_daily_limit_race_marks_failed_and_sends_file_tomorrow(monkeypatch):
    fake_db, fake_tg, _ = _wire_env(monkeypatch, max_proposals=2)
    org = _seed_organizer(fake_db)
    # Simulate check_upload_limit passing before another concurrent insert pushed count to 3.
    monkeypatch.setattr(
        "app.services.limits.check_upload_limit",
        lambda _org_id: SimpleNamespace(allowed=True, reason=None, max_proposals_per_day=2, max_wrong_files_per_day=3),
    )
    for idx in range(2):
        fid = str(uuid4())
        fake_db.tables["proposal_files"].append(
            {
                "id": fid,
                "organizer_id": org["id"],
                "r2_key": f"proposals/{org['id']}/{fid}.pdf",
                "file_name": f"existing_{idx}.pdf",
                "bytes": 10,
                "sha256": f"h{idx}",
                "state": "waiting",
                "created_at": f"2026-12-26T09:0{idx}:00+00:00",
            }
        )

    handlers.handle(_doc_update(111, "late.pdf", "tg_late", msg_id=4))

    late_row = next(r for r in fake_db.tables["proposal_files"] if r["file_name"] == "late.pdf")
    assert late_row["state"] == "failed"
    assert fake_db.tables["processing_jobs"] == []
    assert fake_db.tables["conversations"][0]["data"].get("reading_file_id") is None
    assert fake_tg.sent[-1]["text"] == messages.FILE_TOMORROW.format(max=2, file="late.pdf")
    assert _button_labels(fake_tg.sent[-1]) == [buttons.LABEL_BACK_TO_MENU]


def test_concurrent_race_same_media_group_queues_downloaded_data_without_redownload(monkeypatch):
    fake_db, fake_tg, fake_storage = _wire_env(monkeypatch, max_proposals=5)
    org = _seed_organizer(fake_db)

    def race_fail(_org_id, _file_id, *, media_group_id=None):
        # Another request from the same media group won just before our conditional update.
        conv = fake_db.tables["conversations"][0]
        conv["step"] = "reading"
        conv["data"] = {"reading_file_id": str(uuid4()), "reading_media_group_id": "grp-race"}
        return False

    monkeypatch.setattr(store, "try_set_reading_state", race_fail)
    handlers.handle(_doc_update(111, "second.pdf", "tg2", media_group_id="grp-race"))

    assert fake_tg.downloaded == ["tg2"]
    assert len(fake_storage.saved) == 1
    assert [r["file_name"] for r in store.list_queued_files(org["id"])] == ["second.pdf"]
    assert fake_tg.sent[-1]["text"] == messages.ONE_BY_ONE


def test_concurrent_race_different_group_sends_still_reading_without_saving(monkeypatch):
    fake_db, fake_tg, fake_storage = _wire_env(monkeypatch, max_proposals=5)
    _seed_organizer(fake_db)

    def race_fail(_org_id, _file_id, *, media_group_id=None):
        conv = fake_db.tables["conversations"][0]
        conv["step"] = "reading"
        conv["data"] = {"reading_file_id": str(uuid4()), "reading_media_group_id": "grp-other"}
        return False

    monkeypatch.setattr(store, "try_set_reading_state", race_fail)
    handlers.handle(_doc_update(111, "intruder.pdf", "tg9", media_group_id="grp-mine"))

    assert fake_storage.saved == {}
    assert fake_db.tables["proposal_files"] == []
    assert fake_tg.sent[-1]["text"] == messages.STILL_READING
    assert _button_labels(fake_tg.sent[-1]) == [buttons.LABEL_BACK_TO_MENU]


def test_single_pdf_while_reading_sends_still_reading(monkeypatch):
    fake_db, fake_tg, fake_storage = _wire_env(monkeypatch, max_proposals=5)
    _seed_organizer(fake_db)

    handlers.handle(_doc_update(111, "one.pdf", "tg1", media_group_id="grp-1", msg_id=1))
    handlers.handle(_doc_update(111, "later.pdf", "tg2", msg_id=2))

    assert len(fake_storage.saved) == 1
    assert fake_tg.sent[-1]["text"] == messages.STILL_READING
    assert _button_labels(fake_tg.sent[-1]) == [buttons.LABEL_BACK_TO_MENU]


def test_missing_contact_media_group_sends_contact_once_and_keeps_no_files(monkeypatch):
    fake_db, fake_tg, fake_storage = _wire_env(monkeypatch, max_proposals=5)
    _seed_organizer(fake_db, with_contact=False)

    handlers.handle(_doc_update(111, "a.pdf", "tg1", media_group_id="grp-nc", msg_id=1))
    handlers.handle(_doc_update(111, "b.pdf", "tg2", media_group_id="grp-nc", msg_id=2))
    handlers.handle(_doc_update(111, "c.pdf", "tg3", media_group_id="grp-nc", msg_id=3))

    assert [m["text"] for m in fake_tg.sent] == [messages.CONTACT]
    assert fake_storage.saved == {}
    assert fake_db.tables["proposal_files"] == []
    assert "pending_files" not in fake_db.tables["conversations"][0]["data"]


def test_open_draft_media_group_queues_all_sends_one_by_one_once_and_repeats_step(monkeypatch):
    fake_db, fake_tg, fake_storage = _wire_env(monkeypatch, max_proposals=5)
    org = _seed_organizer(fake_db)
    _seed_draft(fake_db, org["id"], step="draft_summary")

    handlers.handle(_doc_update(111, "g1.pdf", "tg1", media_group_id="grp-d", msg_id=1))
    handlers.handle(_doc_update(111, "g2.pdf", "tg2", media_group_id="grp-d", msg_id=2))
    handlers.handle(_doc_update(111, "g3.pdf", "tg3", media_group_id="grp-d", msg_id=3))

    assert len(fake_storage.saved) == 3
    assert [r["file_name"] for r in store.list_queued_files(org["id"])] == ["g1.pdf", "g2.pdf", "g3.pdf"]
    texts = [m["text"] for m in fake_tg.sent]
    assert texts.count(messages.ONE_BY_ONE) == 1
    assert messages.ANOTHER_PROPOSAL not in texts
    assert fake_tg.sent[0]["buttons"] is None
    assert texts[1].startswith(messages.CHECK_DETAILS)
    assert len(texts) == 2


def test_open_draft_single_pdf_asks_another_and_second_replaces_pending(monkeypatch):
    fake_db, fake_tg, fake_storage = _wire_env(monkeypatch, max_proposals=5)
    org = _seed_organizer(fake_db)
    _seed_draft(fake_db, org["id"], step="draft_summary")

    handlers.handle(_doc_update(111, "second.pdf", "tg2", msg_id=2))
    first_prompt = fake_tg.sent[-1]
    assert first_prompt["text"] == messages.ANOTHER_PROPOSAL
    assert _button_labels(first_prompt) == [buttons.LABEL_DO_NEXT, buttons.LABEL_REPLACE, buttons.LABEL_CANCEL]
    assert fake_tg.downloaded == []

    handlers.handle(_doc_update(111, "third.pdf", "tg3", msg_id=3))
    second_prompt = fake_tg.sent[-1]
    assert (111, first_prompt["msg_id"]) in fake_tg.removed_buttons
    assert fake_db.tables["conversations"][0]["data"]["pending_pdf"]["file_name"] == "third.pdf"

    # Tapping old ANOTHER_PROPOSAL button does nothing.
    count_before = len(fake_tg.sent)
    handlers.handle(_cb_update(111, buttons.QUEUE_NEXT, msg_id=first_prompt["msg_id"]))
    assert len(fake_tg.sent) == count_before

    # Tapping Yes, do it next on the newest prompt queues third.pdf.
    handlers.handle(_cb_update(111, buttons.QUEUE_NEXT, msg_id=second_prompt["msg_id"]))
    assert fake_tg.downloaded == ["tg3"]
    assert [r["file_name"] for r in store.list_queued_files(org["id"])] == ["third.pdf"]
    assert fake_tg.sent[-2]["text"] == messages.DO_NEXT
    assert fake_tg.sent[-2]["buttons"] is None
    assert fake_tg.sent[-1]["text"].startswith(messages.CHECK_DETAILS)
    assert fake_storage.saved


def test_open_draft_cancel_and_menu_forget_pending_pdf(monkeypatch):
    fake_db, fake_tg, _ = _wire_env(monkeypatch, max_proposals=5)
    org = _seed_organizer(fake_db)
    draft = _seed_draft(fake_db, org["id"], step="draft_summary")

    handlers.handle(_doc_update(111, "second.pdf", "tg2", msg_id=2))
    prompt_id = fake_tg.sent[-1]["msg_id"]
    handlers.handle(_cb_update(111, buttons.QUEUE_CANCEL, msg_id=prompt_id))
    assert "pending_pdf" not in fake_db.tables["conversations"][0]["data"]
    assert fake_db.tables["drafts"][0]["status"] == "open"
    assert fake_tg.sent[-1]["text"].startswith(messages.CHECK_DETAILS)

    handlers.handle(_doc_update(111, "third.pdf", "tg3", msg_id=3))
    prompt_id2 = fake_tg.sent[-1]["msg_id"]
    handlers.handle({"message": {"message_id": 4, "chat": {"id": 111, "type": "private"}, "text": "/menu"}})
    assert (111, prompt_id2) in fake_tg.removed_buttons
    assert "pending_pdf" not in fake_db.tables["conversations"][0]["data"]
    assert draft["status"] == "open"
    assert fake_tg.sent[-1]["text"] == messages.SAVED


def test_replace_exact_order_and_replaced_file_counts_toward_limit(monkeypatch):
    fake_db, fake_tg, _ = _wire_env(monkeypatch, max_proposals=3)
    org = _seed_organizer(fake_db)
    draft = _seed_draft(fake_db, org["id"], step="draft_summary")

    handlers.handle(_doc_update(111, "replacement.pdf", "tg_rep", msg_id=2))
    prompt_id = fake_tg.sent[-1]["msg_id"]
    fake_db.events.clear()
    handlers.handle(_cb_update(111, buttons.QUEUE_REPLACE, msg_id=prompt_id))

    assert fake_db.events == ["save_pdf", "drop_draft", "job_insert"]
    assert draft["status"] == "dropped"
    assert fake_tg.sent[-1]["text"] == messages.READING
    assert supabase.files_today(org["id"])["proposals"] == 2


def test_replace_job_failure_rolls_back_draft_and_fails_new_file(monkeypatch):
    fake_db, fake_tg, _ = _wire_env(monkeypatch, max_proposals=3)
    org = _seed_organizer(fake_db)
    draft = _seed_draft(fake_db, org["id"], step="draft_summary")

    handlers.handle(_doc_update(111, "replacement.pdf", "tg_rep", msg_id=2))
    prompt_id = fake_tg.sent[-1]["msg_id"]
    fake_db.fail_job_insert = True
    fake_db.events.clear()
    handlers.handle(_cb_update(111, buttons.QUEUE_REPLACE, msg_id=prompt_id))

    assert fake_db.events == ["save_pdf", "drop_draft", "reopen_draft"]
    assert draft["status"] == "open"
    rep_row = next(r for r in fake_db.tables["proposal_files"] if r["file_name"] == "replacement.pdf")
    assert rep_row["state"] == "failed"
    assert fake_db.tables["conversations"][0]["data"].get("reading_file_id") is None
    assert fake_tg.sent[-2]["text"] == messages.CANT_READ
    assert fake_tg.sent[-2]["buttons"] is None
    assert fake_tg.sent[-1]["text"].startswith(messages.CHECK_DETAILS)
    assert fake_db.tables["conversations"][0]["step"] == "draft_summary"


def test_next_button_after_received_failed_not_proposal_and_on_menu(monkeypatch):
    fake_db, fake_tg, _ = _wire_env(monkeypatch, max_proposals=5)
    org = _seed_organizer(fake_db)
    draft = _seed_draft(fake_db, org["id"], step="draft_summary")

    long_name = "very_long_event_proposal_document_2027_final_v2.pdf"
    fid = str(uuid4())
    fake_db.tables["proposal_files"].append(
        {
            "id": fid,
            "organizer_id": org["id"],
            "r2_key": f"proposals/{org['id']}/{fid}.pdf",
            "file_name": long_name,
            "bytes": 10,
            "sha256": "x",
            "state": "waiting",
            "created_at": "2026-12-26T09:10:00+00:00",
        }
    )

    monkeypatch.setattr(supabase, "confirm_draft", lambda _d, _c: None)
    handlers.handle(_cb_update(111, f"{buttons.DRAFT_CONFIRM_PREFIX}{draft['id']}", msg_id=50))
    received_msg = fake_tg.sent[-1]
    assert received_msg["text"] == messages.RECEIVED.format(event="Night Run")
    next_label = _button_labels(received_msg)[0]
    assert next_label == buttons.next_file_button_label(long_name, 1)
    assert len(next_label.split("▶️ Next: ", 1)[1].split(" (1 left)", 1)[0]) == 30
    assert _button_labels(received_msg)[1] == buttons.LABEL_LATER

    # Menu shows Next when no open draft.
    fake_db.tables["drafts"][0]["status"] = "confirmed"
    handlers.handle({"message": {"message_id": 6, "chat": {"id": 111, "type": "private"}, "text": "/menu"}})
    assert _button_labels(fake_tg.sent[-1])[0] == buttons.next_file_button_label(long_name, 1)

    # Two taps on Next start only one job.
    handlers.handle(_cb_update(111, buttons.QUEUE_START, msg_id=fake_tg.sent[-1]["msg_id"], cb_id="c1"))
    assert fake_tg.sent[-1]["text"] == messages.READING
    handlers.handle(_cb_update(111, buttons.QUEUE_START, msg_id=fake_tg.sent[-1]["msg_id"], cb_id="c2"))
    assert len(fake_db.tables["processing_jobs"]) == 1
    assert fake_tg.sent[-1]["text"] == messages.STILL_READING


def test_after_read_failed_and_not_proposal_show_next_unless_wrong_limit_reached(monkeypatch):
    fake_db, fake_tg, _ = _wire_env(monkeypatch, max_proposals=5, max_wrong=2)
    org = _seed_organizer(fake_db)

    queued_id = str(uuid4())
    fake_db.tables["proposal_files"].append(
        {
            "id": queued_id,
            "organizer_id": org["id"],
            "r2_key": f"proposals/{org['id']}/{queued_id}.pdf",
            "file_name": "next_one.pdf",
            "bytes": 10,
            "sha256": "q",
            "state": "waiting",
            "created_at": "2026-12-26T09:10:00+00:00",
        }
    )

    fail_id = str(uuid4())
    fake_db.tables["proposal_files"].append(
        {
            "id": fail_id,
            "organizer_id": org["id"],
            "r2_key": f"proposals/{org['id']}/{fail_id}.pdf",
            "file_name": "bad.pdf",
            "bytes": 10,
            "sha256": "b",
            "state": "failed",
            "created_at": "2026-12-26T09:05:00+00:00",
        }
    )
    fake_db.tables["conversations"][0]["data"] = {"reading_file_id": fail_id}
    after_read.after_read(fail_id)
    assert fake_tg.sent[-1]["text"] == messages.CANT_READ
    assert _button_callbacks(fake_tg.sent[-1]) == [buttons.QUEUE_START, buttons.MENU_HOME]

    # Now hit wrong_files_limit (2 not_proposal rows) -> Next must be hidden.
    for idx in range(2):
        wid = str(uuid4())
        fake_db.tables["proposal_files"].append(
            {
                "id": wid,
                "organizer_id": org["id"],
                "r2_key": f"proposals/{org['id']}/{wid}.pdf",
                "file_name": f"wrong{idx}.pdf",
                "bytes": 10,
                "sha256": f"w{idx}",
                "state": "not_proposal",
                "created_at": f"2026-12-26T09:2{idx}:00+00:00",
            }
        )
    last_wrong_id = fake_db.tables["proposal_files"][-1]["id"]
    fake_db.tables["conversations"][0]["data"] = {"reading_file_id": last_wrong_id}
    after_read.after_read(last_wrong_id)
    assert fake_tg.sent[-2]["text"] == messages.NOT_PROPOSAL
    assert fake_tg.sent[-1]["text"] == messages.WRONG_FILES_STOP
    assert _button_labels(fake_tg.sent[-1]) == [buttons.LABEL_BACK_TO_MENU]
    assert len(store.list_queued_files(org["id"])) == 1


def test_edit_back_shows_summary_and_which_event_has_back_to_menu(monkeypatch):
    fake_db, fake_tg, _ = _wire_env(monkeypatch)
    org = _seed_organizer(fake_db)
    _seed_draft(fake_db, org["id"], step="draft_edit_pick")

    edit_kb = buttons.edit_fields_keyboard([])
    assert edit_kb[-1] == [{"text": buttons.LABEL_BACK, "callback_data": buttons.DRAFT_EDIT_BACK}]

    which_kb = buttons.which_event_keyboard([{"id": str(uuid4()), "name": "Night Run"}])
    assert which_kb[-1] == [{"text": buttons.LABEL_BACK_TO_MENU, "callback_data": buttons.MENU_HOME}]

    handlers.handle(_cb_update(111, buttons.DRAFT_EDIT_BACK, msg_id=60))
    assert fake_tg.sent[-1]["text"].startswith(messages.CHECK_DETAILS)
    assert fake_db.tables["conversations"][0]["step"] == "draft_summary"


def test_file_during_counter_or_answer_repeats_question(monkeypatch):
    fake_db, fake_tg, fake_storage = _wire_env(monkeypatch)
    org = _seed_organizer(fake_db)
    conv = fake_db.tables["conversations"][0]

    conv["step"] = "answer"
    conv["data"] = {"answer": {"info_id": 1}}
    handlers.handle(_doc_update(111, "x.pdf", "tg1"))
    assert fake_storage.saved == {}
    assert fake_tg.sent[-2]["text"] == messages.NOT_PDF
    assert fake_tg.sent[-1]["text"] == messages.ANSWER_ASK

    conv["step"] = "counter"
    conv["data"] = {"counter": {"offer_id": str(uuid4()), "stage": "both"}}
    handlers.handle(_doc_update(111, "y.pdf", "tg2"))
    assert fake_storage.saved == {}
    assert fake_tg.sent[-2]["text"] == messages.NOT_PDF
    assert fake_tg.sent[-1]["text"] == messages.COUNTER_ASK


def test_no_filename_logged_during_queue_flow(monkeypatch, caplog):
    fake_db, _, _ = _wire_env(monkeypatch, max_proposals=5)
    _seed_organizer(fake_db)
    caplog.set_level(logging.DEBUG)

    secret_name = "SecretEvent_Sophea_012345678.pdf"
    handlers.handle(_doc_update(111, secret_name, "tg1", media_group_id="grp-log"))
    handlers.handle(_doc_update(111, "Second_" + secret_name, "tg2", media_group_id="grp-log"))

    assert secret_name not in caplog.text
    assert "Sophea" not in caplog.text
    assert "012345678" not in caplog.text
