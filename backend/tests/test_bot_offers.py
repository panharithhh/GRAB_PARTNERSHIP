from copy import deepcopy
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.bot import after_read, buttons, group_alert, handlers, messages, store, tell_event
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
                row.setdefault("offer_id", None)
                row.setdefault("needs_reply", False)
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
    def __init__(self) -> None:
        self.next_id = 0
        self.tables: dict[str, list[dict]] = {
            "organizers": [
                {"id": "org-1", "tg_chat_id": 111, "contact_name": "Sophea", "org_name": "Run Club", "phone": "099999999"},
                {"id": "org-2", "tg_chat_id": 222, "contact_name": "Other", "org_name": "Other Org", "phone": "088888888"},
            ],
            "conversations": [
                {"organizer_id": "org-1", "step": "menu", "data": {}},
                {"organizer_id": "org-2", "step": "menu", "data": {}},
            ],
            "requests": [
                {
                    "id": "req-1",
                    "organizer_id": "org-1",
                    "name": "Night Run",
                    "contact_name": "Sophea",
                    "org_name": "Run Club",
                    "phone": "012345678",
                    "support_note": "",
                    "agreed_includes": "",
                    "end_reason": None,
                }
            ],
            "offers": [
                {
                    "id": "off-1",
                    "request_id": "req-1",
                    "amount": 4000,
                    "includes": "Booth and logo",
                    "status": "open",
                    "ends_at": "2027-01-02T16:59:00+00:00",  # 2 January 2027 23:59 in Cambodia
                    "delivered_at": None,
                }
            ],
            "request_events": [],
            "messages": [],
            "drafts": [],
            "proposal_files": [],
            "settings": [
                {"id": 1, "contact_days": 3, "group_alerts": True, "max_proposals_per_day": 3, "max_wrong_files_per_day": 3}
            ],
        }

    def table(self, name: str) -> FakeQuery:
        self.tables.setdefault(name, [])
        return FakeQuery(self, name)


class FakeTelegram:
    def __init__(self) -> None:
        self.next_id = 300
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


def _doc(chat_id: int, msg_id: int = 99) -> dict:
    return {
        "update_id": msg_id,
        "message": {
            "message_id": msg_id,
            "chat": {"id": chat_id, "type": "private"},
            "document": {"file_id": "f-new", "file_name": "p.pdf", "mime_type": "application/pdf", "file_size": 100},
        },
    }


def _labels(markup) -> list[str]:
    return [b["text"] for row in (markup or []) for b in row]


@pytest.fixture
def env(monkeypatch):
    fake_db = FakeDB()
    fake_tg = FakeTelegram()
    delivered: list[str] = []
    counter_calls: list[tuple[str, int, int, str]] = []
    state = {"over_budget": False}

    monkeypatch.setenv("TELEGRAM_STAFF_GROUP_ID", "-100555")
    monkeypatch.setenv("FRONTEND_URL", "https://portal.example.com")
    settings.cache_clear()

    monkeypatch.setattr(store, "db", lambda: fake_db)
    monkeypatch.setattr(supabase, "db", lambda: fake_db)
    monkeypatch.setattr(telegram, "send_message", fake_tg.send_message)
    monkeypatch.setattr(telegram, "send_buttons", fake_tg.send_buttons)
    monkeypatch.setattr(telegram, "answer_callback", fake_tg.answer_callback)
    monkeypatch.setattr(telegram, "remove_buttons", fake_tg.remove_buttons)
    monkeypatch.setattr(telegram, "download_file", fake_tg.download_file)
    monkeypatch.setattr(supabase, "offer_delivered", delivered.append)

    def _check_owner(offer_id: str, chat_id: int) -> dict:
        offer = next((o for o in fake_db.tables["offers"] if o["id"] == offer_id), None)
        if not offer:
            raise RuleError("not_found")
        req = next((r for r in fake_db.tables["requests"] if r["id"] == offer["request_id"]), None)
        org = next((g for g in fake_db.tables["organizers"] if g["id"] == req["organizer_id"]), None)
        if org["tg_chat_id"] != chat_id:
            raise RuleError("not_found")
        if offer["status"] != "open":
            raise RuleError("offer_closed")
        return offer

    def fake_accept(offer_id: str, chat_id: int):
        offer = _check_owner(offer_id, chat_id)
        if state["over_budget"]:
            raise RuleError("over_budget")
        offer["status"] = "accepted"
        return offer["amount"]

    def fake_decline(offer_id: str, chat_id: int):
        offer = _check_owner(offer_id, chat_id)
        offer["status"] = "declined"

    def fake_counter(offer_id: str, chat_id: int, amount: int, includes: str):
        offer = _check_owner(offer_id, chat_id)
        offer["status"] = "countered"
        offer["counter_amount"] = amount
        offer["counter_includes"] = includes
        counter_calls.append((offer_id, chat_id, amount, includes))

    monkeypatch.setattr(supabase, "accept_offer", fake_accept)
    monkeypatch.setattr(supabase, "decline_offer", fake_decline)
    monkeypatch.setattr(supabase, "counter_offer", fake_counter)

    yield fake_db, fake_tg, delivered, counter_calls, state
    settings.cache_clear()


def test_tell_event_sends_offer_and_calls_offer_delivered_and_skips_closed(env):
    db, tg, delivered, _, _ = env
    db.tables["request_events"].extend(
        [
            {"id": 1, "request_id": "req-1", "kind": "offer_sent", "offer_id": "off-1"},
            {"id": 2, "request_id": "req-1", "kind": "offer_sent_again", "offer_id": "off-1"},
        ]
    )

    tell_event.tell_event(1)
    tell_event.tell_event(1)  # duplicate sends nothing

    assert len(tg.sent) == 1
    assert tg.sent[0]["text"] == (
        "Good news! Grab can offer $4,000 for Night Run.\n"
        "Included: Booth and logo.\n"
        "Please reply by 2 January 2027."
    )
    assert _labels(tg.sent[0]["buttons"]) == [
        buttons.LABEL_OFFER_ACCEPT,
        buttons.LABEL_OFFER_COUNTER,
        buttons.LABEL_OFFER_DECLINE,
    ]
    assert db.tables["messages"][0]["request_id"] == "req-1"
    assert db.tables["messages"][0]["offer_id"] == "off-1"
    assert delivered == ["off-1"]

    # Closed offer sends nothing.
    db.tables["offers"][0]["status"] = "ended"
    db.tables["messages"].clear()
    tell_event.tell_event(2)
    assert len(tg.sent) == 1


def test_zero_dollar_offer_omits_included_line_and_dollar_zero(env):
    db, tg, _, _, _ = env
    db.tables["offers"][0].update(amount=0, includes="promo codes")
    db.tables["request_events"].extend(
        [
            {"id": 1, "request_id": "req-1", "kind": "offer_sent", "offer_id": "off-1"},
            {"id": 2, "request_id": "req-1", "kind": "offer_sent_again", "offer_id": "off-1"},
        ]
    )

    tell_event.tell_event(1)
    assert tg.sent[-1]["text"] == (
        "Good news! Grab can offer promo codes for Night Run.\n"
        "Please reply by 2 January 2027."
    )
    assert "$0" not in tg.sent[-1]["text"]
    assert "Included:" not in tg.sent[-1]["text"]

    db.tables["messages"].clear()
    tell_event.tell_event(2)
    assert tg.sent[-1]["text"] == (
        "Our offer is still promo codes for Night Run.\n"
        "Please reply by 2 January 2027."
    )
    assert "$0" not in tg.sent[-1]["text"]
    assert "Included:" not in tg.sent[-1]["text"]


def test_accept_one_line_and_double_tap_is_silent(env):
    db, tg, _, _, _ = env
    db.tables["request_events"].append({"id": 1, "request_id": "req-1", "kind": "offer_sent", "offer_id": "off-1"})
    tell_event.tell_event(1)
    offer_msg_id = tg.sent[-1]["tg_id"]

    handlers.handle(_btn(111, f"{buttons.OFFER_ACCEPT_PREFIX}off-1", offer_msg_id, "cb-a1"))
    assert tg.sent[-1]["text"] == "Thank you! Our team will contact you within 3 working days on 012345678."
    assert (111, offer_msg_id) in tg.removed

    # Second tap: gets offer_closed from DB, status is already accepted -> removes buttons, sends NOTHING.
    count_before = len(tg.sent)
    handlers.handle(_btn(111, f"{buttons.OFFER_ACCEPT_PREFIX}off-1", offer_msg_id, "cb-a2"))
    assert len(tg.sent) == count_before


def test_accept_over_budget_saves_budget_problem_once_and_keeps_offer_open(env):
    db, tg, _, _, state = env
    state["over_budget"] = True
    db.tables["request_events"].append({"id": 1, "request_id": "req-1", "kind": "offer_sent", "offer_id": "off-1"})
    tell_event.tell_event(1)
    offer_msg_id = tg.sent[-1]["tg_id"]

    handlers.handle(_btn(111, f"{buttons.OFFER_ACCEPT_PREFIX}off-1", offer_msg_id, "cb-b1"))
    handlers.handle(_btn(111, f"{buttons.OFFER_ACCEPT_PREFIX}off-1", offer_msg_id, "cb-b2"))

    assert db.tables["offers"][0]["status"] == "open"
    assert (111, offer_msg_id) not in tg.removed
    assert tg.sent[-1]["text"] == messages.OFFER_NO_BUDGET
    problems = [m for m in db.tables["messages"] if m["kind"] == "budget_problem"]
    assert len(problems) == 1
    assert problems[0]["sender"] == "organizer"
    assert problems[0]["needs_reply"] is True
    assert problems[0]["body"] == "Tried to accept, but the budget is full"


def test_other_organizer_and_ended_offer_get_offer_closed(env):
    db, tg, _, _, _ = env
    # Wrong organizer (chat 222) gets OFFER_CLOSED and no details.
    handlers.handle(_btn(222, f"{buttons.OFFER_ACCEPT_PREFIX}off-1", 55, "cb-x"))
    assert tg.sent[-1]["text"] == messages.OFFER_CLOSED
    assert "Night Run" not in tg.sent[-1]["text"]
    assert db.tables["offers"][0]["status"] == "open"

    # Ended offer gets OFFER_CLOSED.
    db.tables["offers"][0]["status"] = "ended"
    handlers.handle(_btn(111, f"{buttons.OFFER_ACCEPT_PREFIX}off-1", 56, "cb-e"))
    assert tg.sent[-1]["text"] == messages.OFFER_CLOSED


def test_decline_keep_and_yes_with_double_tap_silent(env):
    db, tg, _, _, _ = env
    db.tables["request_events"].append({"id": 1, "request_id": "req-1", "kind": "offer_sent", "offer_id": "off-1"})
    tell_event.tell_event(1)
    offer_msg_id = tg.sent[-1]["tg_id"]

    # Add an open draft so Keep shows "Continue my proposal".
    db.tables["drafts"].append({"id": "d-1", "organizer_id": "org-1", "status": "open", "fields": {"name": "Draft 2"}})

    handlers.handle(_btn(111, f"{buttons.OFFER_DECLINE_PREFIX}off-1", offer_msg_id, "cb-d1"))
    sure_msg = tg.sent[-1]
    assert sure_msg["text"] == messages.OFFER_SURE.format(event="Night Run")
    assert _labels(sure_msg["buttons"]) == [
        buttons.LABEL_SUGGEST_CHANGE,
        buttons.LABEL_KEEP_OFFER,
        buttons.LABEL_YES_DECLINE,
    ]
    assert (111, offer_msg_id) not in tg.removed

    # Keep the offer -> OFFER_KEPT + menu with Continue my proposal.
    handlers.handle(_btn(111, f"{buttons.OFFER_KEEP_PREFIX}off-1", sure_msg["tg_id"], "cb-k"))
    assert tg.sent[-2]["text"] == messages.OFFER_KEPT.format(date="2 January 2027")
    assert buttons.LABEL_CONTINUE in _labels(tg.sent[-1]["buttons"])
    assert (111, offer_msg_id) not in tg.removed

    # Decline -> Yes, decline.
    handlers.handle(_btn(111, f"{buttons.OFFER_DECLINE_PREFIX}off-1", offer_msg_id, "cb-d2"))
    sure_id2 = tg.sent[-1]["tg_id"]
    handlers.handle(_btn(111, f"{buttons.OFFER_YES_PREFIX}off-1", sure_id2, "cb-yes1"))
    assert tg.sent[-1]["text"] == messages.OFFER_DECLINED
    assert (111, offer_msg_id) in tg.removed

    # Second tap on Yes, decline -> silent.
    count_before = len(tg.sent)
    handlers.handle(_btn(111, f"{buttons.OFFER_YES_PREFIX}off-1", sure_id2, "cb-yes2"))
    assert len(tg.sent) == count_before


def test_counter_flow_decimals_zero_edit_old_summary_missing_notes_and_confirm(env):
    db, tg, _, counter_calls, _ = env
    db.tables["request_events"].append({"id": 1, "request_id": "req-1", "kind": "offer_sent", "offer_id": "off-1"})
    tell_event.tell_event(1)
    offer_msg_id = tg.sent[-1]["tg_id"]
    db.tables["drafts"].append({"id": "d-1", "organizer_id": "org-1", "status": "open", "fields": {"name": "Draft 2"}})

    handlers.handle(_btn(111, f"{buttons.OFFER_COUNTER_PREFIX}off-1", offer_msg_id, "cb-c1"))
    assert tg.sent[-1]["text"] == messages.COUNTER_ASK

    # Decimal rejected.
    handlers.handle(_txt(111, "1500.50", msg_id=2))
    assert tg.sent[-1]["text"].startswith(messages.WRONG_AMOUNT)

    # Amount only -> asks COUNTER_INCLUDES.
    handlers.handle(_txt(111, "5000", msg_id=3))
    assert tg.sent[-1]["text"] == messages.COUNTER_INCLUDES

    # Includes -> COUNTER_CHECK #1.
    handlers.handle(_txt(111, "Booth and stage logo", msg_id=4))
    check1 = tg.sent[-1]
    assert check1["text"] == messages.COUNTER_CHECK.format(amount="$5,000", includes="Booth and stage logo")
    assert _labels(check1["buttons"]) == [buttons.LABEL_CONFIRM, buttons.LABEL_EDIT, buttons.LABEL_KEEP_OFFER]

    # Edit -> removes old summary buttons and asks COUNTER_ASK again.
    handlers.handle(_btn(111, f"{buttons.COUNTER_EDIT_PREFIX}off-1", check1["tg_id"], "cb-edit"))
    assert (111, check1["tg_id"]) in tg.removed
    assert tg.sent[-1]["text"] == messages.COUNTER_ASK

    # Zero counter -> shows "No money" in COUNTER_CHECK #2.
    handlers.handle(_txt(111, "No money, only promo codes", msg_id=5))
    check2 = tg.sent[-1]
    assert check2["text"] == messages.COUNTER_CHECK.format(amount="No money", includes="promo codes")

    # Tapping Confirm on OLD summary #1 does nothing.
    count_before = len(tg.sent)
    handlers.handle(_btn(111, f"{buttons.COUNTER_CONFIRM_PREFIX}off-1", check1["tg_id"], "cb-old"))
    assert len(tg.sent) == count_before
    assert counter_calls == []

    # Confirm on newest summary #2 -> calls counter_offer (no duplicate chat message), sends COUNTER_SENT + menu.
    handlers.handle(_btn(111, f"{buttons.COUNTER_CONFIRM_PREFIX}off-1", check2["tg_id"], "cb-ok1"))
    assert counter_calls == [("off-1", 111, 0, "promo codes")]
    assert tg.sent[-2]["text"] == messages.COUNTER_SENT
    assert buttons.LABEL_CONTINUE in _labels(tg.sent[-1]["buttons"])
    assert (111, offer_msg_id) in tg.removed

    # Second tap on Confirm -> silent.
    count_before = len(tg.sent)
    handlers.handle(_btn(111, f"{buttons.COUNTER_CONFIRM_PREFIX}off-1", check2["tg_id"], "cb-ok2"))
    assert len(tg.sent) == count_before


def test_counter_confirm_with_missing_notes_reasks_counter_ask(env):
    db, tg, _, _, _ = env
    # Counter notes are gone, offer is still open -> sends COUNTER_ASK again.
    handlers.handle(_btn(111, f"{buttons.COUNTER_CONFIRM_PREFIX}off-1", 77, "cb-lost"))
    assert tg.sent[-1]["text"] == messages.COUNTER_ASK
    assert db.tables["conversations"][0]["step"] == "counter"


def test_counter_with_file_menu_and_after_read(env):
    db, tg, _, _, _ = env
    fid = str(uuid4())
    db.tables["proposal_files"].append(
        {
            "id": fid,
            "organizer_id": "org-1",
            "r2_key": f"proposals/org-1/{fid}.pdf",
            "file_name": "p.pdf",
            "bytes": 100,
            "sha256": "abc",
            "state": "failed",
            "ai_result": None,
        }
    )
    assert store.try_set_reading_state("org-1", fid)

    # Start counter while PDF is reading -> keeps reading_file_id.
    handlers.handle(_btn(111, f"{buttons.OFFER_COUNTER_PREFIX}off-1", 10, "cb-c"))
    assert db.tables["conversations"][0]["data"]["reading_file_id"] == fid
    assert db.tables["conversations"][0]["step"] == "counter"

    # File sent during counter -> does NOT start a new read; repeats current counter question.
    handlers.handle(_doc(111, msg_id=20))
    assert tg.downloads == []
    assert tg.sent[-1]["text"] == messages.COUNTER_ASK

    # /menu during counter stops the counter; offer stays open and reading_file_id stays.
    handlers.handle(_txt(111, "/menu", msg_id=21))
    assert "counter" not in db.tables["conversations"][0]["data"]
    assert db.tables["conversations"][0]["data"]["reading_file_id"] == fid
    assert db.tables["offers"][0]["status"] == "open"

    # Restart counter, then PDF read finishes -> sends result and stops counter; offer stays open.
    handlers.handle(_btn(111, f"{buttons.OFFER_COUNTER_PREFIX}off-1", 10, "cb-c2"))
    after_read.after_read(fid)
    assert tg.sent[-1]["text"] == messages.CANT_READ
    assert "counter" not in db.tables["conversations"][0]["data"]
    assert "reading_file_id" not in db.tables["conversations"][0]["data"]
    assert db.tables["offers"][0]["status"] == "open"


def test_group_offer_alerts_and_no_organizer_message(env):
    db, tg, _, _, _ = env
    db.tables["request_events"].extend(
        [
            {"id": 10, "request_id": "req-1", "kind": "offer_accepted", "offer_id": "off-1"},
            {"id": 11, "request_id": "req-1", "kind": "offer_countered", "offer_id": "off-1"},
            {"id": 12, "request_id": "req-1", "kind": "offer_declined", "offer_id": "off-1"},
        ]
    )

    tell_event.tell_event(10)
    tell_event.tell_event(11)
    tell_event.tell_event(12)

    assert [m["chat_id"] for m in tg.sent] == [-100555, -100555, -100555]
    assert [m["text"] for m in tg.sent] == [
        "Offer accepted: Night Run\nhttps://portal.example.com/requests/req-1",
        "Counter offer: Night Run\nhttps://portal.example.com/requests/req-1",
        "Offer declined: Night Run\nhttps://portal.example.com/requests/req-1",
    ]
    assert db.tables["messages"] == []
