from copy import deepcopy
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest

from app.bot import after_read, buttons, faq_flow, handlers, messages, parse_answers, queue_flow, store
from app.services import jobs, storage, supabase, telegram
from tests.fakedb import get_table_schema, parse_select_columns, project_row, validate_column, validate_write_row

NOW = datetime.now(timezone.utc)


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
                found = sorted(found, key=lambda r: r.get(col) if r.get(col) is not None else "", reverse=desc)
            if self._limit is not None:
                found = found[: self._limit]
            return SimpleNamespace(data=[project_row(r, self._selected_cols) for r in found])

        if self._op == "insert":
            validate_write_row(self.table, self._payload, is_insert=True)
            row = deepcopy(self._payload)
            if self.table in ("messages", "processing_jobs", "bot_questions"):
                self.db.next_id += 1
                row["id"] = self.db.next_id
            if self.table == "messages":
                row.setdefault("delivery", "sent")
                row.setdefault("tg_message_id", None)
                row.setdefault("needs_reply", False)
            if self.table == "proposal_files":
                row.setdefault("created_at", NOW.isoformat())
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
            elif self.table == "conversations":
                row.setdefault("step", "menu")
                row.setdefault("data", {})
                row.setdefault("quiet_until", None)
                row.setdefault("busy_told_at", None)
            rows.append(row)
            return SimpleNamespace(data=[deepcopy(row)])

        raise AssertionError(f"Unsupported op {self._op}")


class FakeDB:
    def __init__(self) -> None:
        self.next_id = 0
        self.tables: dict[str, list[dict]] = {
            "organizers": [
                {"id": "org-1", "tg_chat_id": 111, "contact_name": "Sophea", "org_name": "Night Org", "phone": "012345678"}
            ],
            "conversations": [
                {"organizer_id": "org-1", "step": "menu", "data": {}, "quiet_until": None, "busy_told_at": None}
            ],
            "messages": [],
            "proposal_files": [],
            "processing_jobs": [],
            "drafts": [],
            "requests": [],
            "offers": [],
            "info_requests": [],
            "bot_answers": [{"id": 1, "question": "How?", "answer": "Send a PDF.", "other_words": "", "show_as_button": True, "position": 1, "removed_at": None}],
            "bot_questions": [],
            "rules_versions": [],
            "settings": [{"id": 1, "max_proposals_per_day": 3, "max_wrong_files_per_day": 3, "contact_days": 3, "group_alerts": True}],
        }

    def table(self, name: str) -> FakeQuery:
        return FakeQuery(self, name)


class FakeTelegram:
    def __init__(self) -> None:
        self.next_msg_id = 100
        self.sent: list[dict] = []
        self.removed: list[tuple[int, int]] = []

    def send_message(self, chat_id: int, text: str) -> int:
        self.next_msg_id += 1
        self.sent.append({"chat_id": chat_id, "text": text, "buttons": None, "msg_id": self.next_msg_id})
        return self.next_msg_id

    def send_buttons(self, chat_id: int, text: str, markup) -> int:
        self.next_msg_id += 1
        self.sent.append({"chat_id": chat_id, "text": text, "buttons": markup, "msg_id": self.next_msg_id})
        return self.next_msg_id

    def remove_buttons(self, chat_id: int, message_id: int) -> None:
        self.removed.append((chat_id, message_id))

    def answer_callback(self, _cb_id: str) -> None:
        return None

    def download_file(self, _file_id: str) -> bytes:
        return b"%PDF-1.4 ok"


@pytest.fixture
def env(monkeypatch):
    db = FakeDB()
    tg = FakeTelegram()
    monkeypatch.setattr(supabase, "db", lambda: db)
    monkeypatch.setattr(store, "db", lambda: db)
    monkeypatch.setattr(supabase, "files_today", lambda _o: {"wrong": 0, "proposals": 0})
    monkeypatch.setattr(telegram, "send_message", tg.send_message)
    monkeypatch.setattr(telegram, "send_buttons", tg.send_buttons)
    monkeypatch.setattr(telegram, "remove_buttons", tg.remove_buttons)
    monkeypatch.setattr(telegram, "answer_callback", tg.answer_callback)
    monkeypatch.setattr(telegram, "download_file", tg.download_file)
    monkeypatch.setattr(storage, "save_pdf", lambda o, f, _d: f"proposals/{o}/{f}.pdf")
    return db, tg


def _txt(text: str, msg_id: int = 1) -> dict:
    return {"message": {"message_id": msg_id, "chat": {"id": 111, "type": "private"}, "text": text}}


def _cb(data: str, msg_id: int = 50, cb_id: str = "cb1") -> dict:
    return {
        "callback_query": {
            "id": cb_id,
            "data": data,
            "message": {"message_id": msg_id, "chat": {"id": 111, "type": "private"}},
        }
    }


def _labels(entry: dict) -> list[str]:
    return [b["text"] for row in (entry["buttons"] or []) for b in row]


# Row 1: stuck reading_file_id recovery & jobs._gave_up
def test_row1_recover_stuck_reading_no_job_failed_and_done(env):
    db, tg = env
    conv = db.tables["conversations"][0]

    # 1. Waiting/running job is normal -> not recovered.
    f_wait = str(uuid4())
    db.tables["proposal_files"].append(
        {"id": f_wait, "organizer_id": "org-1", "r2_key": f"proposals/org-1/{f_wait}.pdf", "file_name": "a.pdf", "bytes": 10, "sha256": "a", "state": "waiting", "created_at": (NOW - timedelta(minutes=20)).isoformat()}
    )
    db.tables["processing_jobs"].append(
        {"id": 1, "kind": "read_proposal", "unique_key": f"read_proposal:{f_wait}", "input": {"file_id": f_wait}, "state": "running", "started_at": NOW.isoformat(), "created_at": NOW.isoformat()}
    )
    conv.update(step="reading", data={"reading_file_id": f_wait})
    assert after_read.recover_stuck_reading("org-1", f_wait, now=NOW) is False
    assert conv["data"]["reading_file_id"] == f_wait

    # 2. No job after 10 minutes -> mark failed, send CANT_READ, clear reading_file_id.
    f_nojob = str(uuid4())
    db.tables["proposal_files"].append(
        {"id": f_nojob, "organizer_id": "org-1", "r2_key": f"proposals/org-1/{f_nojob}.pdf", "file_name": "b.pdf", "bytes": 10, "sha256": "b", "state": "waiting", "created_at": (NOW - timedelta(minutes=11)).isoformat()}
    )
    conv.update(step="reading", data={"reading_file_id": f_nojob})
    handlers.handle(_cb(buttons.MENU_SEND))
    assert tg.sent[-1]["text"] == messages.CANT_READ
    assert "reading_file_id" not in conv["data"]
    row_nojob = next(r for r in db.tables["proposal_files"] if r["id"] == f_nojob)
    assert row_nojob["state"] == "failed"

    # 3. Done job older than 2 minutes -> calls after_read once.
    f_done = str(uuid4())
    db.tables["proposal_files"].append(
        {"id": f_done, "organizer_id": "org-1", "r2_key": f"proposals/org-1/{f_done}.pdf", "file_name": "c.pdf", "bytes": 10, "sha256": "c", "state": "not_proposal", "created_at": (NOW - timedelta(minutes=10)).isoformat()}
    )
    db.tables["processing_jobs"].append(
        {"id": 2, "kind": "read_proposal", "unique_key": f"read_proposal:{f_done}", "input": {"file_id": f_done}, "state": "done", "started_at": (NOW - timedelta(minutes=3)).isoformat(), "created_at": (NOW - timedelta(minutes=5)).isoformat()}
    )
    conv.update(step="reading", data={"reading_file_id": f_done})
    assert after_read.recover_stuck_reading("org-1", f_done, now=NOW) is True
    assert tg.sent[-1]["text"] == messages.NOT_PROPOSAL
    sent_count = len(tg.sent)
    assert after_read.recover_stuck_reading("org-1", f_done, now=NOW) is False or len(tg.sent) == sent_count


def test_row1_jobs_gave_up_calls_fail_and_notify_and_isolates_errors(monkeypatch):
    called = []
    monkeypatch.setattr(after_read, "fail_and_notify", lambda fid: called.append(fid))
    jobs._gave_up({"kind": "read_proposal", "input": {"file_id": "fid-1"}})
    assert called == ["fid-1"]

    # Must not raise if fail_and_notify fails.
    monkeypatch.setattr(after_read, "fail_and_notify", lambda _fid: (_ for _ in ()).throw(RuntimeError("boom")))
    jobs._gave_up({"kind": "read_proposal", "input": {"file_id": "fid-2"}})


# Row 2: location, contact card, poll keep step and save safe placeholder
@pytest.mark.parametrize(
    ("extra", "placeholder"),
    [
        ({"location": {"latitude": 11.5, "longitude": 104.9}}, "[location]"),
        ({"contact": {"phone_number": "012345678", "first_name": "Secret"}}, "[contact]"),
        ({"poll": {"question": "Secret poll?"}}, "[poll]"),
    ],
)
def test_row2_non_text_keeps_step_repeats_prompt_and_saves_placeholder(env, extra, placeholder):
    db, tg = env
    db.tables["conversations"][0].update(step="ask_team", data={})
    msg = {"message_id": 5, "chat": {"id": 111, "type": "private"}, **extra}
    handlers.handle({"message": msg})

    assert db.tables["conversations"][0]["step"] == "ask_team"
    assert db.tables["messages"][0]["body"] == placeholder
    assert "Secret" not in str(db.tables["messages"][0]["body"])
    assert tg.sent[-2]["text"] == messages.TEXT_OR_PDF
    assert tg.sent[-2]["buttons"] is None
    assert tg.sent[-1]["text"] == messages.ASK_TEAM
    assert _labels(tg.sent[-1]) == [buttons.LABEL_BACK_TO_MENU]


# Rows 3, 4 & 11: length caps (200 / 300) and emoji/whitespace rejection
def test_rows_3_4_11_length_caps_and_emoji_or_space_refused(env):
    db, tg = env
    # Contact: 201 chars and emoji-only rejected with SHORT_ANSWER.
    r_long = parse_answers.parse_contact("a" * 201, ["contact_name"])
    assert r_long.updates == {} and r_long.text_error == messages.SHORT_ANSWER
    r_emoji = parse_answers.parse_contact("😀👍", ["contact_name"])
    assert r_emoji.updates == {} and r_emoji.text_error == messages.SHORT_ANSWER

    # Draft name/venue: 201 chars and emoji-only rejected.
    val, err = parse_answers.validate_short_text("v" * 201)
    assert val is None and err == messages.SHORT_ANSWER
    val2, err2 = parse_answers.validate_short_text("🎉✨")
    assert val2 is None and err2 == messages.SHORT_ANSWER

    # Counter includes: 300 ok, 301 rejected, emoji-only rejected.
    ok = parse_answers.parse_counter("a" * 300, need_amount=False, need_includes=True)
    assert ok.includes == "a" * 300 and ok.error is None
    too_long = parse_answers.parse_counter("a" * 301, need_amount=False, need_includes=True)
    assert too_long.includes is None and too_long.error == messages.SHORT_ANSWER
    emoji_inc = parse_answers.parse_counter("😀🔥", need_amount=False, need_includes=True)
    assert emoji_inc.includes is None and emoji_inc.error == messages.SHORT_ANSWER

    # Answer to staff: whitespace / emoji refused without calling answer_info.
    db.tables["conversations"][0].update(step="answer", data={"answer": {"info_id": 7, "question_message_id": 99}})
    handlers.handle(_txt("😀👍"))
    assert tg.sent[-1]["text"] == f"{messages.SHORT_ANSWER}\n\n{messages.ANSWER_ASK}"
    assert db.tables["conversations"][0]["step"] == "answer"


# Row 6: greeting in typing step repeats step; at summary opens menu and cleans up
def test_row6_greeting_in_typing_step_vs_summary(env):
    db, tg = env
    conv = db.tables["conversations"][0]
    db.tables["organizers"][0]["contact_name"] = None
    conv.update(step="contact", data={})
    handlers.handle(_txt("hi"))
    assert conv["step"] == "contact"
    assert db.tables["organizers"][0]["contact_name"] is None
    assert messages.ASK_NAME in tg.sent[-1]["text"]

    # At summary -> opens menu with HELLO and cleans up old summary buttons.
    draft_id = str(uuid4())
    db.tables["drafts"].append(
        {"id": draft_id, "organizer_id": "org-1", "file_id": str(uuid4()), "fields": {"name": "Night Run"}, "missing": [], "status": "open"}
    )
    conv.update(step="draft_summary", data={"summary_message_id": 77, "pending_pdf": {"tg_file_id": "x"}, "another_message_id": 88})
    handlers.handle(_txt("hello"))
    assert conv["step"] == "menu"
    assert "summary_message_id" not in conv["data"]
    assert "pending_pdf" not in conv["data"]
    assert {(111, 77), (111, 88)}.issubset(set(tg.removed))
    assert tg.sent[-1]["text"] == messages.HELLO
    assert _labels(tg.sent[-1])[0] == buttons.LABEL_CONTINUE


# Row 7: Ask a question, My proposals, FAQ button leave current step keeping draft/offer/question open
def test_row7_ask_and_my_proposals_leave_step_without_dropping_state(env):
    db, tg = env
    conv = db.tables["conversations"][0]
    db.tables["drafts"].append(
        {"id": str(uuid4()), "organizer_id": "org-1", "file_id": str(uuid4()), "fields": {"name": "Open Draft"}, "missing": [], "status": "open"}
    )
    conv.update(step="counter", data={"counter": {"offer_id": "off-1"}, "summary_message_id": 55})

    handlers.handle(_cb(buttons.MENU_ASK))
    assert conv["step"] == "menu"
    assert "counter" not in conv["data"]
    assert db.tables["drafts"][0]["status"] == "open"
    assert tg.sent[-1]["text"] == messages.ASK_WHAT

    conv.update(step="counter", data={"counter": {"offer_id": "off-1"}})
    handlers.handle(_cb(f"{buttons.FAQ_ANSWER_PREFIX}1"))
    assert conv["step"] == "menu"
    assert "counter" not in conv["data"]
    assert tg.sent[-1]["text"] == "Send a PDF."

    conv.update(step="ask_team", data={})
    handlers.handle(_cb(buttons.MENU_MINE))
    assert conv["step"] == "menu"


# Row 8: repeat ASK_TEAM and WHICH_EVENT after voice/Khmer/non-PDF
def test_row8_repeat_ask_team_and_which_event_after_notice(env):
    db, tg = env
    conv = db.tables["conversations"][0]
    conv.update(step="ask_team", data={})
    handlers.handle({"message": {"message_id": 1, "chat": {"id": 111, "type": "private"}, "voice": {"file_id": "v1"}}})
    assert tg.sent[-2]["text"] == messages.NO_VOICE
    assert tg.sent[-2]["buttons"] is None
    assert tg.sent[-1]["text"] == messages.ASK_TEAM

    db.tables["requests"].extend(
        [
            {"id": "r1", "organizer_id": "org-1", "name": "Ev 1", "status": "submitted", "submitted_at": "2026-12-20"},
            {"id": "r2", "organizer_id": "org-1", "name": "Ev 2", "status": "submitted", "submitted_at": "2026-12-21"},
        ]
    )
    conv.update(step="ask_pick", data={"ask_grab": {"message_id": 1}})
    handlers.handle(_txt("សួស្តី"))
    assert tg.sent[-2]["text"] == messages.ENGLISH_ONLY
    assert tg.sent[-2]["buttons"] is None
    assert tg.sent[-1]["text"] == messages.WHICH_EVENT


# Row 12: sanitize file names (strip control chars/newlines, cap at 100 chars)
def test_row12_clean_file_name():
    assert queue_flow.clean_file_name("line1\nline2\r\t\x00name.pdf") == "line1 line2 name.pdf"
    assert queue_flow.clean_file_name("   \n\t  ") == "proposal.pdf"
    assert queue_flow.clean_file_name(None) == "proposal.pdf"
    long_name = "a" * 150 + ".pdf"
    assert len(queue_flow.clean_file_name(long_name)) == 100


# Row 13: telegram clips >4096 chars and My proposals shows newest 10
def test_row13_telegram_clips_long_text_and_my_proposals_limits_to_10(env, monkeypatch):
    db, _ = env
    sent_payloads = []

    def handler(request: httpx.Request) -> httpx.Response:
        import json

        sent_payloads.append(json.loads(request.content.decode()))
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 1}})

    monkeypatch.setattr(telegram, "_transport", httpx.MockTransport(handler))
    monkeypatch.setattr(telegram, "send_message", telegram.__dict__["send_message"])
    res = telegram._clip_text("x" * 5000)
    assert len(res) == 4096
    assert res.endswith("…")

    for i in range(15):
        db.tables["requests"].append(
            {
                "id": f"req-{i}",
                "organizer_id": "org-1",
                "name": f"Event {i:02d}",
                "status": "submitted",
                "end_reason": None,
                "submitted_at": f"2026-12-{i + 1:02d}T00:00:00+00:00",
            }
        )
    newest = store.list_requests_for_organizer("org-1")
    assert len(newest) == 10
    assert newest[0]["name"] == "Event 14"
    assert newest[-1]["name"] == "Event 05"
