import pytest

from tests.fakedb import FakeDB, load_schema


def test_schema_loaded_from_sql_migrations():
    schema = load_schema()
    assert len(schema) == 19
    # Includes columns added by 002_ai_rules.sql.
    assert "reach_percent" in schema["rules_versions"].columns
    assert "event_types" in schema["rules_versions"].columns
    # Includes multi-column line in requests.
    assert {"contact_name", "org_name", "phone"}.issubset(schema["requests"].columns)
    # Primary key without default is required on insert.
    assert "organizer_id" in schema["conversations"].not_null_no_default
    # Enum checks are parsed for state, status, kind, sender, delivery.
    assert "offer_sent" in schema["request_events"].enum_checks["kind"]
    assert "budget_problem" in schema["messages"].enum_checks["kind"]
    assert "waiting" in schema["messages"].enum_checks["delivery"]
    assert "bot" in schema["messages"].enum_checks["sender"]
    assert "open" in schema["offers"].enum_checks["status"]
    assert "proposal" in schema["proposal_files"].enum_checks["state"]


def test_select_projects_requested_columns_only():
    db = FakeDB(
        request_events=[
            {"id": 1, "request_id": "r1", "kind": "offer_sent", "offer_id": "off-1", "note": "hi"}
        ]
    )
    projected = db.table("request_events").select("id,kind").execute().data[0]
    assert projected == {"id": 1, "kind": "offer_sent"}
    assert "offer_id" not in projected

    everything = db.table("request_events").select("*").execute().data[0]
    assert everything["offer_id"] == "off-1"


def test_unknown_table_and_columns_raise_errors():
    db = FakeDB(organizers=[{"id": "o1", "tg_chat_id": 1}])

    with pytest.raises(ValueError, match="Unknown table"):
        db.table("no_such_table")
    with pytest.raises(ValueError, match="Unknown column"):
        db.table("organizers").select("id,nope")
    with pytest.raises(ValueError, match="Unknown column"):
        db.table("organizers").eq("nope", 1)
    with pytest.raises(ValueError, match="Unknown column"):
        db.table("organizers").insert({"tg_chat_id": 2, "nope": "x"}).execute()
    with pytest.raises(ValueError, match="Unknown column"):
        db.table("organizers").update({"nope": "x"}).eq("id", "o1").execute()


def test_enum_and_not_null_constraints_are_enforced():
    db = FakeDB(messages=[])

    with pytest.raises(ValueError, match="Invalid value"):
        db.table("messages").insert(
            {"organizer_id": "o1", "sender": "nobody", "body": "hi"}
        ).execute()

    with pytest.raises(ValueError, match="Invalid value"):
        db.table("messages").insert(
            {"organizer_id": "o1", "sender": "bot", "kind": "bad_kind", "body": "hi"}
        ).execute()

    with pytest.raises(ValueError, match="Invalid value"):
        db.table("messages").insert(
            {"organizer_id": "o1", "sender": "bot", "delivery": "queued", "body": "hi"}
        ).execute()

    with pytest.raises(ValueError, match="Missing NOT NULL"):
        db.table("messages").insert({"organizer_id": "o1", "sender": "bot"}).execute()

    with pytest.raises(ValueError, match="Missing NOT NULL"):
        db.table("conversations").insert({"step": "menu"}).execute()
