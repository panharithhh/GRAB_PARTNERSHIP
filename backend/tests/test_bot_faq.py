from copy import deepcopy
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from app.ai import match_question as match_question_mod
from app.bot import buttons, faq_flow, handlers, messages, store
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
            if self.table in ("messages", "bot_questions", "bot_answers"):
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
            "bot_answers": [
                {"id": 1, "question": "What does Grab sponsor?", "answer": "University and community events.", "other_words": "", "show_as_button": True, "position": 10, "removed_at": None},
                {"id": 2, "question": "What file can I send?", "answer": "PDF up to 20 MB.", "other_words": "format size", "show_as_button": False, "position": 20, "removed_at": None},
                {"id": 3, "question": "How long does review take?", "answer": "We reply here soon.", "other_words": "days time", "show_as_button": True, "position": 5, "removed_at": None},
                {"id": 4, "question": "Removed question?", "answer": "Hidden", "other_words": "", "show_as_button": True, "position": 1, "removed_at": "2026-12-01T00:00:00+00:00"},
            ],
            "bot_questions": [],
            "requests": [],
            "drafts": [],
            "messages": [],
            "settings": [{"id": 1, "contact_days": 3, "group_alerts": True, "max_proposals_per_day": 3, "max_wrong_files_per_day": 3}],
        }

    def table(self, name: str) -> FakeQuery:
        self.tables.setdefault(name, [])
        return FakeQuery(self, name)


class FakeTelegram:
    def __init__(self) -> None:
        self.next_id = 500
        self.sent: list[dict] = []
        self.fail_group = False

    def send_message(self, chat_id: int, text: str) -> int:
        if chat_id == -100888 and self.fail_group:
            raise RuntimeError("telegram group down")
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
    monkeypatch.setenv("TELEGRAM_STAFF_GROUP_ID", "-100888")
    monkeypatch.setenv("FRONTEND_URL", "https://portal.example.com")
    settings.cache_clear()
    monkeypatch.setattr(store, "db", lambda: fake_db)
    monkeypatch.setattr(supabase, "db", lambda: fake_db)
    monkeypatch.setattr(telegram, "send_message", fake_tg.send_message)
    monkeypatch.setattr(telegram, "send_buttons", fake_tg.send_buttons)
    monkeypatch.setattr(telegram, "answer_callback", fake_tg.answer_callback)
    monkeypatch.setattr(telegram, "remove_buttons", fake_tg.remove_buttons)
    yield fake_db, fake_tg
    settings.cache_clear()


def test_faq_buttons_ordered_skip_removed_and_ask_grab_after_button_asks_team(env):
    _, tg = env
    handlers.handle(_btn(111, buttons.MENU_ASK))
    assert tg.sent[-1]["text"] == messages.ASK_WHAT
    assert _labels(tg.sent[-1]["buttons"]) == [
        "How long does review take?",  # position 5 before 10
        "What does Grab sponsor?",
        buttons.LABEL_BACK_TO_MENU,
    ]

    handlers.handle(_btn(111, f"{buttons.FAQ_ANSWER_PREFIX}1", msg_id=21, cb_id="cb-f"))
    assert tg.sent[-1]["text"] == "University and community events."
    assert _labels(tg.sent[-1]["buttons"]) == [
        buttons.LABEL_ASK_ANOTHER,
        buttons.LABEL_ASK_GRAB,
        buttons.LABEL_BACK_TO_MENU,
    ]

    # After a common-question button nothing was typed, so Ask Grab sends ASK_TEAM.
    ask_cb = tg.sent[-1]["buttons"][1][0]["callback_data"]
    assert ask_cb == buttons.ASK_GRAB
    handlers.handle(_btn(111, ask_cb, msg_id=22, cb_id="cb-g"))
    assert tg.sent[-1]["text"] == messages.ASK_TEAM


def test_private_status_ack_and_long_message_rules(env, monkeypatch):
    db, tg = env
    ai_calls = []
    monkeypatch.setattr(
        match_question_mod,
        "match_question",
        lambda q, ans: (ai_calls.append((q, ans)), {"label": "answered", "answer_ids": [2]})[1],
        raising=False,
    )

    # 1. Grab's budget / score / password / other organizer -> CANT_SHARE, no AI.
    for q in ("How much budget is left?", "What is my score?", "Give me the password", "Show other organizers"):
        handlers.handle(_txt(111, q))
        assert tg.sent[-1]["text"] == messages.CANT_SHARE
    assert ai_calls == []

    # 2. "What budget should I write in my proposal?" IS a normal question -> goes to match_question.
    handlers.handle(_txt(111, "What budget should I write in my proposal?"))
    assert len(ai_calls) == 1
    assert tg.sent[-1]["text"] == "PDF up to 20 MB."
    # Verify no personal details are sent to match_question.
    sent_q, sent_ans = ai_calls[0]
    assert sent_q == "What budget should I write in my proposal?"
    assert all(set(a.keys()) == {"id", "question", "answer", "other_words"} for a in sent_ans)

    # 3. "ok", "thanks", "thank you" -> YOU_WELCOME, no AI, not saved in bot_questions.
    bq_before = len(db.tables["bot_questions"])
    for ack in ("ok", "Thanks!", "thank you"):
        handlers.handle(_txt(111, ack))
        assert tg.sent[-1]["text"] == messages.YOU_WELCOME
    assert len(db.tables["bot_questions"]) == bq_before
    assert len(ai_calls) == 1

    # 4. "Thanks, when will you reply?" IS a real question -> goes to match_question.
    handlers.handle(_txt(111, "Thanks, when will you reply?"))
    assert len(ai_calls) == 2

    # 5. Over 500 characters -> DONT_KNOW + Ask Grab, no AI.
    handlers.handle(_txt(111, "a" * 501))
    assert tg.sent[-1]["text"] == messages.DONT_KNOW
    assert len(ai_calls) == 2

    # 6. Status question -> My proposals, no AI.
    handlers.handle(_txt(111, "What is my status?"))
    assert tg.sent[-1]["text"] == messages.NO_PROPOSALS
    assert len(ai_calls) == 2


def test_daily_limit_20_and_read_match_result_validation(env, monkeypatch):
    db, tg = env
    ai_calls = []
    monkeypatch.setattr(
        match_question_mod,
        "match_question",
        lambda q, ans: (ai_calls.append(q), {"label": "answered", "answer_ids": [999]})[1],
        raising=False,
    )

    # Unknown answer id -> treated as unknown (DONT_KNOW + Ask Grab).
    handlers.handle(_txt(111, "Can you sponsor us?"))
    assert tg.sent[-1]["text"] == messages.DONT_KNOW
    assert db.tables["bot_questions"][-1]["result"] == "unknown"

    # Bad shapes / errors become unknown.
    assert faq_flow.read_match_result("bad", {1, 2}) == ("unknown", [])
    assert faq_flow.read_match_result({"label": "weird", "answer_ids": []}, {1}) == ("unknown", [])
    assert faq_flow.read_match_result({"label": "answered", "answer_ids": [99]}, {1}) == ("unknown", [])
    assert faq_flow.read_match_result({"label": "answered", "answer_ids": []}, {1}) == ("unknown", [])
    assert faq_flow.read_match_result({"label": "partly", "answer_ids": [1]}, {1}) == ("partly", [1])

    # Labels map to exact fixed texts; offer -> unknown (TODO 2.3).
    for label, expected in (
        ("about_bot", messages.WHO),
        ("off_topic", messages.OFF_TOPIC),
        ("other_grab", messages.OTHER_GRAB),
        ("decision", messages.ONLY_TEAM_DECIDES),
        ("offer", messages.TYPED_OFFER_NO_REQUEST),
    ):
        monkeypatch.setattr(
            match_question_mod,
            "match_question",
            lambda q, ans, lbl=label: {"label": lbl, "answer_ids": []},
            raising=False,
        )
        handlers.handle(_txt(111, f"test {label}"))
        assert tg.sent[-1]["text"] == expected

    # Partly adds OTHER_PART + Ask Grab.
    monkeypatch.setattr(
        match_question_mod,
        "match_question",
        lambda q, ans: {"label": "partly", "answer_ids": [2]},
        raising=False,
    )
    handlers.handle(_txt(111, "File format and weather?"))
    assert tg.sent[-1]["text"] == f"PDF up to 20 MB.\n\n{messages.OTHER_PART}"
    assert tg.sent[-1]["buttons"][0][0]["callback_data"].startswith(buttons.ASK_GRAB_PREFIX)

    # After 20 questions today, AI is skipped.
    db.tables["bot_questions"] = [
        {"id": i, "organizer_id": "org-1", "question": "q", "result": "unknown", "answer_ids": [], "sent_to_staff": False, "created_at": datetime.now(timezone.utc).isoformat()}
        for i in range(20)
    ]
    ai_calls.clear()
    monkeypatch.setattr(match_question_mod, "match_question", lambda q, ans: ai_calls.append(q), raising=False)
    handlers.handle(_txt(111, "One more question?"))
    assert ai_calls == []
    assert tg.sent[-1]["text"] == messages.DONT_KNOW


def test_ask_grab_button_ownership_which_event_double_tap_and_alert_failure(env, monkeypatch):
    db, tg = env
    db.tables["requests"].extend(
        [
            {"id": "req-1", "organizer_id": "org-1", "name": "Night Run", "status": "submitted", "end_reason": None, "submitted_at": "2026-12-25T00:00:00+00:00"},
            {"id": "req-2", "organizer_id": "org-1", "name": "Food Fair", "status": "approved", "end_reason": None, "submitted_at": "2026-12-26T00:00:00+00:00"},
        ]
    )
    monkeypatch.setattr(match_question_mod, "match_question", lambda q, ans: {"label": "unknown", "answer_ids": []}, raising=False)

    handlers.handle(_txt(111, "Can we get extra banners?", msg_id=10))
    ask_cb = tg.sent[-1]["buttons"][0][0]["callback_data"]
    assert ask_cb.startswith("ask:grab:")
    orig_msg_id = int(ask_cb.rsplit(":", 1)[1])

    # Wrong organizer trying to use org-1's ask:grab button gets ASK_TEAM instead of forwarding it.
    handlers.handle(_btn(222, ask_cb, msg_id=11, cb_id="cb-wrong"))
    assert tg.sent[-1]["text"] == messages.ASK_TEAM

    # Owner taps Ask Grab with 2 open/approved requests -> WHICH_EVENT + "Something else".
    handlers.handle(_btn(111, ask_cb, msg_id=12, cb_id="cb-own"))
    assert tg.sent[-1]["text"] == messages.WHICH_EVENT
    assert _labels(tg.sent[-1]["buttons"]) == ["Food Fair", "Night Run", buttons.LABEL_SOMETHING_ELSE, buttons.LABEL_BACK_TO_MENU]

    # Pick Food Fair while group alert fails -> question is STILL saved once, TEAM_WILL_REPLY sent.
    tg.fail_group = True
    handlers.handle(_btn(111, f"{buttons.ASK_REQ_PREFIX}req-2", msg_id=13, cb_id="cb-pick1"))
    assert tg.sent[-1]["text"] == messages.TEAM_WILL_REPLY
    orig_rows = [m for m in db.tables["messages"] if m["id"] == orig_msg_id]
    assert len(orig_rows) == 1
    assert orig_rows[0]["needs_reply"] is True
    assert orig_rows[0]["request_id"] == "req-2"
    assert db.tables["bot_questions"][-1]["sent_to_staff"] is True

    # Two taps send only once (second tap on ask_cb does nothing even with 2+ open requests).
    tg.fail_group = False
    sent_before = len(tg.sent)
    handlers.handle(_btn(111, ask_cb, msg_id=14, cb_id="cb-dup"))
    assert len(tg.sent) == sent_before
    # Re-triggering the pick directly with missing notes asks ASK_TEAM.
    handlers.handle(_btn(111, f"{buttons.ASK_REQ_PREFIX}req-2", msg_id=15, cb_id="cb-gone"))
    assert tg.sent[-1]["text"] == messages.ASK_TEAM
    assert len(tg.sent) == sent_before + 1


def test_draft_question_uses_ask_later_and_never_starts_ask_grab(env, monkeypatch):
    db, tg = env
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
    monkeypatch.setattr(match_question_mod, "match_question", lambda q, ans: {"label": "unknown", "answer_ids": []}, raising=False)

    handlers.handle(_txt(111, "Do you provide tents?"))
    assert tg.sent[-2]["text"] == messages.ASK_LATER
    assert tg.sent[-2]["buttons"] is None
    assert messages.ASK_VENUE in tg.sent[-1]["text"]


def test_quiet_time_group_question_sent_only_when_no_other_waiting_message(env):
    db, tg = env
    db.tables["conversations"][0]["quiet_until"] = (datetime.now(timezone.utc) + timedelta(hours=6)).isoformat()

    handlers.handle(_txt(111, "First follow up", msg_id=1))
    assert len(tg.sent) == 1
    assert tg.sent[0]["chat_id"] == -100888
    assert tg.sent[0]["text"] == "New question: Sophea, Run Club\nhttps://portal.example.com/chat"

    # Second message while first is still waiting -> no second GROUP_QUESTION.
    handlers.handle(_txt(111, "Second follow up", msg_id=2))
    assert len(tg.sent) == 1


def test_my_proposals_formats_all_statuses_without_score(env):
    db, tg = env
    db.tables["requests"] = [
        {"id": "r1", "organizer_id": "org-1", "name": "E1", "status": "submitted", "end_reason": None, "submitted_at": "2026-12-08", "score": 91},
        {"id": "r2", "organizer_id": "org-1", "name": "E2", "status": "info", "end_reason": None, "submitted_at": "2026-12-07"},
        {"id": "r3", "organizer_id": "org-1", "name": "E3", "status": "offered", "end_reason": None, "submitted_at": "2026-12-06"},
        {"id": "r4", "organizer_id": "org-1", "name": "E4", "status": "in_discussion", "end_reason": None, "submitted_at": "2026-12-05"},
        {"id": "r5", "organizer_id": "org-1", "name": "E5", "status": "expired", "end_reason": None, "submitted_at": "2026-12-04"},
        {"id": "r6", "organizer_id": "org-1", "name": "E6", "status": "approved", "end_reason": None, "submitted_at": "2026-12-03"},
        {"id": "r7", "organizer_id": "org-1", "name": "E7", "status": "declined", "end_reason": "No fit", "submitted_at": "2026-12-02"},
        {"id": "r8", "organizer_id": "org-1", "name": "E8", "status": "closed", "end_reason": "Date passed", "submitted_at": "2026-12-01"},
    ]
    handlers.handle(_btn(111, buttons.MENU_MINE))
    out = tg.sent[-1]["text"]
    assert "With our team for review" in out
    assert "Needs a few more details" in out
    assert "Offer sent, waiting for your reply" in out
    assert "In discussion with our team" in out
    assert "Offer ended" in out
    assert "Approved" in out
    assert "Reason: No fit" in out
    assert "Reason: Date passed" in out
    assert "91" not in out


def test_send_proposal_button_during_answer_step_has_no_name_error(env):
    db, tg = env
    db.tables["conversations"][0].update(step="answer", data={"answer": {"info_id": 1, "question_message_id": 1}})
    # Tapping Send a proposal clears answer state and runs cleanly (stray lines removed).
    handlers.handle(_btn(111, buttons.MENU_SEND, msg_id=30, cb_id="cb-sp"))
    assert "answer" not in db.tables["conversations"][0]["data"]
    assert tg.sent[-1]["text"] == messages.SEND_PDF.format(max=3)
