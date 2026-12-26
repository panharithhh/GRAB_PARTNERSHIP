from copy import deepcopy
import datetime
import logging
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.bot import after_read, buttons, draft_flow, handlers, messages, parse_answers, store
from app.services import supabase, telegram
from app.services.supabase import RuleError
from tests.fakedb import get_table_schema, parse_select_columns, project_row, validate_column, validate_write_row

FIXED_TODAY = datetime.date(2026, 12, 26)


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
    def __init__(self) -> None:
        self.next_id = 0
        self.tables: dict[str, list[dict]] = {
            "organizers": [],
            "conversations": [],
            "messages": [],
            "requests": [],
            "proposal_files": [],
            "drafts": [],
            "processing_jobs": [],
            "rules_versions": [
                {
                    "version": 1,
                    "cities": list(store.DEFAULT_CITIES),
                    "event_types": list(store.DEFAULT_EVENT_TYPES),
                }
            ],
            "settings": [
                {
                    "id": 1,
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
        self.next_id = 700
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


def _text_update(chat_id: int, text: str, msg_id: int = 10) -> dict:
    return {
        "update_id": msg_id,
        "message": {
            "message_id": msg_id,
            "chat": {"id": chat_id, "type": "private"},
            "text": text,
        },
    }


def _btn_update(chat_id: int, data: str, msg_id: int, cb_id: str = "cb-1") -> dict:
    return {
        "update_id": msg_id + 1000,
        "callback_query": {
            "id": cb_id,
            "data": data,
            "message": {"message_id": msg_id, "chat": {"id": chat_id, "type": "private"}},
        },
    }


def _doc_update(chat_id: int, msg_id: int = 99) -> dict:
    return {
        "update_id": msg_id,
        "message": {
            "message_id": msg_id,
            "chat": {"id": chat_id, "type": "private"},
            "document": {
                "file_id": "new-pdf",
                "file_name": "second.pdf",
                "mime_type": "application/pdf",
                "file_size": 500,
            },
        },
    }


def _button_labels(markup) -> list[str]:
    return [btn["text"] for row in (markup or []) for btn in row]


def _complete_fields(**overrides) -> dict:
    base = {
        "name": "Khmer Food Fair",
        "event_type": "Festival",
        "city": "Siem Reap",
        "event_date": "2027-03-14",
        "venue": "Riverside Park",
        "people": 1200,
        "support_amount": 5000,
        "support_note": "promo codes",
        "packages": [],
    }
    base.update(overrides)
    return base


def _seed_proposal_and_draft(
    db: FakeDB,
    org_id: str,
    fields: dict | None,
    *,
    create_draft: bool = True,
) -> tuple[str, str | None]:
    file_id = str(uuid4())
    db.tables["proposal_files"].append(
        {
            "id": file_id,
            "organizer_id": org_id,
            "r2_key": f"proposals/{org_id}/{file_id}.pdf",
            "file_name": "proposal.pdf",
            "bytes": 1000,
            "sha256": "abc",
            "state": "proposal",
            "ai_result": {"is_proposal": True, "is_single_event": True},
        }
    )
    assert store.try_set_reading_state(org_id, file_id)
    if not create_draft:
        return file_id, None
    draft_id = str(uuid4())
    db.tables["drafts"].append(
        {
            "id": draft_id,
            "organizer_id": org_id,
            "file_id": file_id,
            "fields": deepcopy(fields or {}),
            "missing": [],
            "status": "open",
        }
    )
    return file_id, draft_id


@pytest.fixture
def env(monkeypatch):
    fake_db = FakeDB()
    fake_tg = FakeTelegram()

    monkeypatch.setattr(parse_answers, "today_cambodia", lambda: FIXED_TODAY)
    monkeypatch.setattr(store, "db", lambda: fake_db)
    monkeypatch.setattr(supabase, "db", lambda: fake_db)
    monkeypatch.setattr(
        supabase,
        "files_today",
        lambda _org_id: {"wrong": 0, "proposals": 0},
    )
    monkeypatch.setattr(telegram, "send_message", fake_tg.send_message)
    monkeypatch.setattr(telegram, "send_buttons", fake_tg.send_buttons)
    monkeypatch.setattr(telegram, "answer_callback", fake_tg.answer_callback)
    monkeypatch.setattr(telegram, "remove_buttons", fake_tg.remove_buttons)
    monkeypatch.setattr(telegram, "download_file", fake_tg.download_file)

    def fake_confirm_draft(draft_id: str, chat_id: int) -> str:
        org = next((o for o in fake_db.tables["organizers"] if o["tg_chat_id"] == chat_id), None)
        draft = next((d for d in fake_db.tables["drafts"] if d["id"] == draft_id), None)
        if not org or not draft or draft["organizer_id"] != org["id"]:
            raise RuleError("not_found")
        if draft["status"] != "open":
            raise RuleError("already_changed")
        if draft["missing"]:
            raise RuleError("details_missing")
        for pkg in draft["fields"].get("packages") or []:
            if pkg.get("amount") is None:
                raise RuleError("details_missing")
        dt = datetime.date.fromisoformat(draft["fields"]["event_date"])
        if dt <= FIXED_TODAY:
            raise RuleError("date_has_passed")
        draft["status"] = "confirmed"
        req_id = str(uuid4())
        fake_db.tables["requests"].append({"id": req_id, "organizer_id": org["id"], "file_id": draft["file_id"]})
        return req_id

    monkeypatch.setattr(supabase, "confirm_draft", fake_confirm_draft)

    org = store.get_or_create_organizer(101)
    store.update_organizer_contact(
        org["id"],
        {"contact_name": "Sophea", "org_name": "Campus Club", "phone": "012345678"},
    )
    return fake_db, fake_tg, store.get_or_create_organizer(101)


def test_after_read_missing_draft_marks_file_failed_and_sends_cant_read(env, caplog):
    db, tg, org = env
    file_id, _ = _seed_proposal_and_draft(db, org["id"], None, create_draft=False)

    with caplog.at_level(logging.WARNING):
        after_read.after_read(file_id)

    assert db.tables["proposal_files"][0]["state"] == "failed"
    assert tg.sent[-1]["text"] == messages.CANT_READ
    assert "Sophea" not in caplog.text


def test_complete_draft_shows_summary_with_support_note(env):
    db, tg, org = env
    file_id, draft_id = _seed_proposal_and_draft(db, org["id"], _complete_fields())

    after_read.after_read(file_id)

    assert db.tables["drafts"][0]["missing"] == []
    assert tg.sent[-1]["text"] == (
        f"{messages.CHECK_DETAILS}\n\n"
        "Khmer Food Fair\n"
        "Festival in Siem Reap\n"
        "14 March 2027\n"
        "Riverside Park\n"
        "1,200 people\n"
        "Support: $5,000, promo codes"
    )
    assert _button_labels(tg.sent[-1]["buttons"]) == [buttons.LABEL_CONFIRM, buttons.LABEL_EDIT]
    assert db.tables["conversations"][0]["data"]["summary_message_id"] == tg.sent[-1]["tg_id"]
    assert draft_id is not None


def test_past_date_in_pdf_sends_wrong_date_before_missing_list_and_yearless_date(env):
    db, tg, org = env
    file_id, _ = _seed_proposal_and_draft(
        db,
        org["id"],
        _complete_fields(event_date="2026-12-26"),  # today in Cambodia -> missing
    )

    after_read.after_read(file_id)

    assert db.tables["drafts"][0]["missing"] == ["event_date"]
    assert tg.sent[-1]["text"] == (
        f"{messages.WRONG_DATE}\n\n"
        f"{messages.ONE_MISSING}\n"
        f"1. {messages.ASK_DATE}"
    )

    # Reply with a date without a year -> picks next time it comes (14 March 2027).
    handlers.handle(_text_update(101, "14 March"))
    assert db.tables["drafts"][0]["fields"]["event_date"] == "2027-03-14"
    assert db.tables["drafts"][0]["missing"] == []
    assert messages.CHECK_DETAILS in tg.sent[-1]["text"]


def test_one_missing_venue_keeps_commas_and_non_list_numbers_stay_intact(env):
    db, tg, org = env
    file_id, _ = _seed_proposal_and_draft(db, org["id"], _complete_fields(venue=None))
    after_read.after_read(file_id)

    assert tg.sent[-1]["text"] == f"{messages.ONE_MISSING}\n1. {messages.ASK_VENUE}"
    handlers.handle(_text_update(101, "Koh Pich, Phnom Penh"))
    assert db.tables["drafts"][0]["fields"]["venue"] == "Koh Pich, Phnom Penh"

    # Also verify "2.5k" and "14.03.2027" are never treated as list numbers.
    file_id2, _ = _seed_proposal_and_draft(
        db,
        org["id"],
        _complete_fields(event_date=None, support_amount=None, support_note=""),
    )
    # Clear open status on first draft so second draft is the open one.
    db.tables["drafts"][0]["status"] = "dropped"
    after_read.after_read(file_id2)

    handlers.handle(_text_update(101, "14.03.2027\n2.5k", msg_id=12))
    fields2 = db.tables["drafts"][1]["fields"]
    assert fields2["event_date"] == "2027-03-14"
    assert fields2["support_amount"] == 2500
    assert "Support: $2,500" in tg.sent[-1]["text"]


def test_unnumbered_answers_never_guess_bare_number_or_partial_texts(env):
    db, tg, org = env
    file_id, _ = _seed_proposal_and_draft(
        db,
        org["id"],
        _complete_fields(
            name=None,
            city=None,
            event_date=None,
            venue=None,
            people=None,
            support_amount=None,
            support_note="",
        ),
    )
    after_read.after_read(file_id)

    # Bare number "1500" when BOTH people and support are missing, and 1 text "Night Run"
    # when BOTH name and venue are missing -> neither is guessed; city and date ARE saved.
    handlers.handle(_text_update(101, "Night Run\nsiem reap\n14 March 2027\n1500", msg_id=2))
    draft = db.tables["drafts"][0]
    assert draft["fields"]["city"] == "Siem Reap"
    assert draft["fields"]["event_date"] == "2027-03-14"
    assert draft["fields"]["name"] is None
    assert draft["fields"]["venue"] is None
    assert draft["fields"]["people"] is None
    assert draft["fields"]["support_amount"] is None
    assert draft["missing"] == ["name", "venue", "people", "support"]

    # Now send comma-separated with 1,200 people, $5,000, and exact 2 remaining texts -> all saved!
    handlers.handle(_text_update(101, "Night Run, Olympic Stadium, 1,200, $5,000", msg_id=3))
    draft = db.tables["drafts"][0]
    assert draft["fields"]["name"] == "Night Run"
    assert draft["fields"]["venue"] == "Olympic Stadium"
    assert draft["fields"]["people"] == 1200
    assert draft["fields"]["support_amount"] == 5000
    assert draft["missing"] == []
    assert messages.CHECK_DETAILS in tg.sent[-1]["text"]


def test_numbered_answers_match_positions_and_unknown_city_type_saved(env):
    db, tg, org = env
    file_id, _ = _seed_proposal_and_draft(
        db,
        org["id"],
        _complete_fields(event_type=None, city=None, venue=None),
    )
    after_read.after_read(file_id)

    # Answer only #2 (city, not on list) and #1 (type, not on list) out of order.
    handlers.handle(_text_update(101, "2) Poipet\n1. Gala Dinner", msg_id=2))
    draft = db.tables["drafts"][0]
    assert draft["fields"]["event_type"] == "Gala Dinner"
    assert draft["fields"]["city"] == "Poipet"
    assert draft["missing"] == ["venue"]
    assert tg.sent[-1]["text"] == (
        f"{messages.THANK_YOU}\n\n{messages.STILL_MISSING}\n1. {messages.ASK_VENUE}"
    )


def test_multiple_wrong_answers_show_every_reason_once(env):
    db, tg, org = env
    file_id, _ = _seed_proposal_and_draft(
        db,
        org["id"],
        _complete_fields(event_date=None, people=None, support_amount=None, support_note=""),
    )
    after_read.after_read(file_id)

    # Ambiguous date + 0 people + Riel + second bad amount -> each distinct reason shown once.
    handlers.handle(
        _text_update(101, "1. 03/04/2027\n2. 0\n3. 500,000 riel", msg_id=2)
    )
    reply = tg.sent[-1]["text"]
    lead, still = reply.split(f"\n\n{messages.STILL_MISSING}\n", 1)
    assert lead.splitlines() == [
        messages.WRONG_DATE,
        messages.WRONG_PEOPLE,
        messages.WRONG_AMOUNT,
    ]
    assert "1." in still and "2." in still and "3." in still

    # Two USD amounts are also rejected.
    handlers.handle(_text_update(101, "3. $3,000 or $5,000", msg_id=3))
    assert tg.sent[-1]["text"].startswith(messages.WRONG_AMOUNT)


def test_no_money_promo_codes_and_question_repeats_step(env):
    db, tg, org = env
    file_id, _ = _seed_proposal_and_draft(
        db,
        org["id"],
        _complete_fields(support_amount=None, support_note=""),
    )
    after_read.after_read(file_id)
    first_prompt = tg.sent[-1]["text"]

    # Question ending with "?" is not saved and repeats the current step.
    handlers.handle(_text_update(101, "Can Grab provide promo codes?", msg_id=2))
    assert db.tables["drafts"][0]["fields"]["support_amount"] is None
    assert tg.sent[-1]["text"] == first_prompt

    # "No money, only promo codes" -> 0 and note "promo codes".
    handlers.handle(_text_update(101, "No money, only promo codes", msg_id=3))
    draft = db.tables["drafts"][0]
    assert draft["fields"]["support_amount"] == 0
    assert draft["fields"]["support_note"] == "promo codes"
    assert "Support: no money, promo codes" in tg.sent[-1]["text"]


def test_packages_missing_price_summary_and_edit_flow(env):
    db, tg, org = env
    file_id, _ = _seed_proposal_and_draft(
        db,
        org["id"],
        _complete_fields(
            support_amount=None,
            support_note="",
            packages=[
                {"name": "Gold", "amount": 10000, "includes": "Main stage logo, booth"},
                {"name": "Silver", "amount": None, "includes": "Banner logo"},
            ],
        ),
    )
    after_read.after_read(file_id)

    # Does not ask for support_amount; asks only for Silver package price.
    assert db.tables["drafts"][0]["missing"] == ["package_price:1"]
    assert tg.sent[-1]["text"] == (
        f"{messages.ONE_MISSING}\n1. {messages.PACKAGE_PRICE.format(package='Silver')}"
    )

    handlers.handle(_text_update(101, "$5,000", msg_id=2))
    first_summary_msg = tg.sent[-1]
    assert "Packages:\n• Gold, $10,000\n• Silver, $5,000" in first_summary_msg["text"]
    assert "Banner logo" not in first_summary_msg["text"]

    # Tap Edit on the summary -> check exact Edit button labels.
    draft_id = db.tables["drafts"][0]["id"]
    handlers.handle(
        _btn_update(101, f"{buttons.DRAFT_EDIT_PREFIX}{draft_id}", msg_id=first_summary_msg["tg_id"])
    )
    assert tg.sent[-1]["text"] == messages.EDIT_WHICH
    assert _button_labels(tg.sent[-1]["buttons"]) == [
        "Event name",
        "Event type",
        "City",
        "Date",
        "Venue",
        "People",
        "Gold price",
        "Silver price",
        buttons.LABEL_BACK,
    ]

    # Edit Gold price.
    edit_menu_id = tg.sent[-1]["tg_id"]
    handlers.handle(_btn_update(101, f"{buttons.EDIT_PKG_PREFIX}0", msg_id=edit_menu_id, cb_id="cb-pkg"))
    assert tg.sent[-1]["text"] == messages.ASK_PACKAGE_PRICE.format(package="Gold")

    handlers.handle(_text_update(101, "12k", msg_id=3))
    second_summary_msg = tg.sent[-1]
    assert "• Gold, $12,000" in second_summary_msg["text"]

    # Edit Venue with a comma in the name -> whole message stays together.
    handlers.handle(
        _btn_update(101, f"{buttons.DRAFT_EDIT_PREFIX}{draft_id}", msg_id=second_summary_msg["tg_id"], cb_id="cb-e2")
    )
    handlers.handle(
        _btn_update(101, f"{buttons.EDIT_FIELD_PREFIX}venue", msg_id=tg.sent[-1]["tg_id"], cb_id="cb-v")
    )
    handlers.handle(_text_update(101, "Koh Pich, Phnom Penh", msg_id=4))
    third_summary_msg = tg.sent[-1]
    assert "Koh Pich, Phnom Penh" in third_summary_msg["text"]

    # Tapping Confirm on an OLD summary message does nothing.
    count_before = len(tg.sent)
    handlers.handle(
        _btn_update(101, f"{buttons.DRAFT_CONFIRM_PREFIX}{draft_id}", msg_id=first_summary_msg["tg_id"], cb_id="old")
    )
    assert len(tg.sent) == count_before
    assert db.tables["requests"] == []


def test_confirm_unexpected_error_keeps_buttons_and_double_tap_creates_one_request(env, monkeypatch):
    db, tg, org = env
    file_id, draft_id = _seed_proposal_and_draft(db, org["id"], _complete_fields())
    after_read.after_read(file_id)
    summary_id = tg.sent[-1]["tg_id"]
    tg.removed.clear()

    # 1. Unexpected error: buttons are NOT removed and draft stays open for retry.
    real_confirm = supabase.confirm_draft
    monkeypatch.setattr(supabase, "confirm_draft", lambda d_id, c_id: (_ for _ in ()).throw(RuntimeError("db blip")))
    handlers.handle(
        _btn_update(101, f"{buttons.DRAFT_CONFIRM_PREFIX}{draft_id}", msg_id=summary_id, cb_id="try-1")
    )
    assert tg.removed == []
    assert db.tables["drafts"][0]["status"] == "open"
    assert db.tables["conversations"][0]["data"]["summary_message_id"] == summary_id

    # 2. Retry works -> removes buttons, sends RECEIVED once, clears draft keys.
    monkeypatch.setattr(supabase, "confirm_draft", real_confirm)
    handlers.handle(
        _btn_update(101, f"{buttons.DRAFT_CONFIRM_PREFIX}{draft_id}", msg_id=summary_id, cb_id="try-2")
    )
    assert (101, summary_id) in tg.removed
    assert tg.sent[-1]["text"] == messages.RECEIVED.format(event="Khmer Food Fair")
    assert _button_labels(tg.sent[-1]["buttons"]) == [buttons.LABEL_BACK_TO_MENU]
    assert len(db.tables["requests"]) == 1
    assert db.tables["conversations"][0]["step"] == "menu"
    assert "summary_message_id" not in db.tables["conversations"][0]["data"]

    # 3. Second tap on Confirm creates no new request and sends nothing.
    sent_count = len(tg.sent)
    handlers.handle(
        _btn_update(101, f"{buttons.DRAFT_CONFIRM_PREFIX}{draft_id}", msg_id=summary_id, cb_id="try-3")
    )
    assert len(db.tables["requests"]) == 1
    assert len(tg.sent) == sent_count


def test_confirm_rule_errors_date_has_passed_details_missing_and_already_changed(env, monkeypatch):
    db, tg, org = env
    file_id, draft_id = _seed_proposal_and_draft(db, org["id"], _complete_fields())
    after_read.after_read(file_id)
    summary_id = tg.sent[-1]["tg_id"]

    # date_has_passed -> asks for a new date with WRONG_DATE.
    monkeypatch.setattr(
        supabase, "confirm_draft", lambda d_id, c_id: (_ for _ in ()).throw(RuleError("date_has_passed"))
    )
    handlers.handle(_btn_update(101, f"{buttons.DRAFT_CONFIRM_PREFIX}{draft_id}", msg_id=summary_id, cb_id="c1"))
    assert tg.sent[-1]["text"].startswith(messages.WRONG_DATE)
    assert messages.ASK_DATE in tg.sent[-1]["text"]
    assert db.tables["drafts"][0]["missing"] == ["event_date"]

    # Fix date to get back to summary.
    handlers.handle(_text_update(101, "20 April 2027", msg_id=2))
    summary_id2 = tg.sent[-1]["tg_id"]

    # details_missing -> asks for missing details.
    db.tables["drafts"][0]["fields"]["venue"] = None
    monkeypatch.setattr(
        supabase, "confirm_draft", lambda d_id, c_id: (_ for _ in ()).throw(RuleError("details_missing"))
    )
    handlers.handle(_btn_update(101, f"{buttons.DRAFT_CONFIRM_PREFIX}{draft_id}", msg_id=summary_id2, cb_id="c2"))
    assert messages.ASK_VENUE in tg.sent[-1]["text"]

    # Restore summary, then already_changed -> sends nothing.
    handlers.handle(_text_update(101, "Riverside Park", msg_id=3))
    summary_id3 = tg.sent[-1]["tg_id"]
    sent_before = len(tg.sent)
    monkeypatch.setattr(
        supabase, "confirm_draft", lambda d_id, c_id: (_ for _ in ()).throw(RuleError("already_changed"))
    )
    handlers.handle(_btn_update(101, f"{buttons.DRAFT_CONFIRM_PREFIX}{draft_id}", msg_id=summary_id3, cb_id="c3"))
    assert len(tg.sent) == sent_before


def test_menu_saves_draft_continue_resumes_and_new_pdf_repeats_step(env):
    db, tg, org = env
    file_id, _ = _seed_proposal_and_draft(db, org["id"], _complete_fields(venue=None))
    after_read.after_read(file_id)

    # /menu keeps the draft and sends SAVED with "Continue my proposal".
    handlers.handle(_text_update(101, "/menu", msg_id=2))
    assert tg.sent[-1]["text"] == messages.SAVED
    assert _button_labels(tg.sent[-1]["buttons"])[0] == buttons.LABEL_CONTINUE

    # Tapping "Send a proposal" while draft is open does NOT start a new read; repeats current step.
    handlers.handle(_btn_update(101, buttons.MENU_SEND, msg_id=tg.sent[-1]["tg_id"], cb_id="send-while-open"))
    assert messages.ASK_VENUE in tg.sent[-1]["text"]

    # Sending a new single PDF while draft is open does NOT download; asks ANOTHER_PROPOSAL.
    handlers.handle(_doc_update(101, msg_id=3))
    assert tg.downloads == []
    assert tg.sent[-1]["text"] == messages.ANOTHER_PROPOSAL
    handlers.handle(_btn_update(101, buttons.QUEUE_CANCEL, msg_id=tg.sent[-1]["tg_id"], cb_id="cancel-1"))
    assert messages.ASK_VENUE in tg.sent[-1]["text"]

    # Go to /menu again, tap Continue -> goes back to missing details; answer -> goes to summary;
    # /menu then Continue -> goes back to summary!
    handlers.handle(_text_update(101, "/menu", msg_id=4))
    handlers.handle(_btn_update(101, buttons.DRAFT_CONTINUE, msg_id=tg.sent[-1]["tg_id"], cb_id="cont-1"))
    assert messages.ASK_VENUE in tg.sent[-1]["text"]

    handlers.handle(_text_update(101, "Koh Pich", msg_id=5))
    assert messages.CHECK_DETAILS in tg.sent[-1]["text"]

    handlers.handle(_text_update(101, "/menu", msg_id=6))
    assert tg.sent[-1]["text"] == messages.SAVED
    handlers.handle(_btn_update(101, buttons.DRAFT_CONTINUE, msg_id=tg.sent[-1]["tg_id"], cb_id="cont-2"))
    assert messages.CHECK_DETAILS in tg.sent[-1]["text"]
