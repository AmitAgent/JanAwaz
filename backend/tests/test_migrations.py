from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect

BACKEND = Path(__file__).resolve().parents[1]
TABLES = {
    "users",
    "contact_methods",
    "complaints",
    "audit_events",
    "connections",
    "user_connections",
    "media_assets",
    "evidence_exceptions",
    "otp_challenges",
    "auth_sessions",
    "submissions",
    "submission_events",
    "reminders",
    "escalations",
}


def _config(url: str) -> Config:
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "migrations"))
    cfg.set_main_option("sqlalchemy.url", url)
    return cfg


def test_migration_applies_and_rolls_back(tmp_path):
    url = f"sqlite:///{tmp_path / 'm.db'}"
    cfg = _config(url)

    command.upgrade(cfg, "head")
    assert TABLES <= set(inspect(create_engine(url)).get_table_names())

    command.downgrade(cfg, "base")
    assert not TABLES & set(inspect(create_engine(url)).get_table_names())


def test_migration_0002_adds_complaint_connection_id(tmp_path):
    url = f"sqlite:///{tmp_path / 'm2.db'}"
    cfg = _config(url)

    command.upgrade(cfg, "0001")
    cols = {c["name"] for c in inspect(create_engine(url)).get_columns("complaints")}
    assert "connection_id" not in cols

    command.upgrade(cfg, "head")
    cols = {c["name"] for c in inspect(create_engine(url)).get_columns("complaints")}
    assert "connection_id" in cols

    command.downgrade(cfg, "0001")
    cols = {c["name"] for c in inspect(create_engine(url)).get_columns("complaints")}
    assert "connection_id" not in cols


def test_migration_0003_adds_media_tables(tmp_path):
    url = f"sqlite:///{tmp_path / 'm3.db'}"
    cfg = _config(url)

    command.upgrade(cfg, "0002")
    tables = set(inspect(create_engine(url)).get_table_names())
    assert not {"media_assets", "evidence_exceptions"} & tables

    command.upgrade(cfg, "head")
    engine = create_engine(url)
    assert {"media_assets", "evidence_exceptions"} <= set(inspect(engine).get_table_names())
    index_names = {i["name"] for i in inspect(engine).get_indexes("media_assets")}
    assert "uq_media_assets_video_sha256" in index_names

    command.downgrade(cfg, "0002")
    tables = set(inspect(create_engine(url)).get_table_names())
    assert not {"media_assets", "evidence_exceptions"} & tables


def test_migration_0004_adds_auth_tables(tmp_path):
    url = f"sqlite:///{tmp_path / 'm4.db'}"
    cfg = _config(url)

    command.upgrade(cfg, "0003")
    tables = set(inspect(create_engine(url)).get_table_names())
    assert not {"otp_challenges", "auth_sessions"} & tables

    command.upgrade(cfg, "head")
    engine = create_engine(url)
    assert {"otp_challenges", "auth_sessions"} <= set(inspect(engine).get_table_names())
    uniques = {u["name"] for u in inspect(engine).get_unique_constraints("auth_sessions")}
    assert "uq_auth_sessions_token_hash" in uniques

    command.downgrade(cfg, "0003")
    tables = set(inspect(create_engine(url)).get_table_names())
    assert not {"otp_challenges", "auth_sessions"} & tables


def _check_names(engine) -> set[str]:
    return {c["name"] for c in inspect(engine).get_check_constraints("complaints")}


def test_migration_0005_adds_approval_columns_and_rules(tmp_path):
    import uuid

    from sqlalchemy import text
    from sqlalchemy.exc import IntegrityError

    url = f"sqlite:///{tmp_path / 'm5.db'}"
    cfg = _config(url)

    command.upgrade(cfg, "0004")
    engine = create_engine(url)
    cols = {c["name"] for c in inspect(engine).get_columns("complaints")}
    assert not {"approved_at", "approved_hash"} & cols
    before = _check_names(engine)

    uid, cid = uuid.uuid4().hex, uuid.uuid4().hex
    now = "2026-12-02 00:00:00"
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO users (id, is_active, created_at, updated_at) VALUES (:i, 1, :n, :n)"
            ),
            {"i": uid, "n": now},
        )
        conn.execute(
            text(
                "INSERT INTO complaints (id, user_id, status, created_at, updated_at) "
                "VALUES (:c, :u, 'draft', :n, :n)"
            ),
            {"c": cid, "u": uid, "n": now},
        )

    command.upgrade(cfg, "0005")
    engine = create_engine(url)
    cols = {c["name"] for c in inspect(engine).get_columns("complaints")}
    assert {"approved_at", "approved_hash"} <= cols
    assert {"ck_complaints_status_valid", "ck_complaints_approved_has_proof"} <= _check_names(
        engine
    )
    # The old, double-prefixed status constraint is gone (it only allowed 'draft').
    assert "ck_complaints_ck_complaints_status_valid" not in _check_names(engine)

    with engine.begin() as conn:  # the existing draft survived untouched
        assert conn.execute(text("SELECT status FROM complaints")).scalar() == "draft"
    with pytest.raises(IntegrityError), engine.begin() as conn:
        conn.execute(text("UPDATE complaints SET status = 'approved'"))  # no proof
    with engine.begin() as conn:
        conn.execute(
            text("UPDATE complaints SET status = 'approved', approved_at = :n, approved_hash = :h"),
            {"n": now, "h": "a" * 64},
        )

    command.downgrade(cfg, "0004")
    engine = create_engine(url)
    cols = {c["name"] for c in inspect(engine).get_columns("complaints")}
    assert not {"approved_at", "approved_hash"} & cols
    assert _check_names(engine) == before  # the exact earlier schema is back
    with engine.begin() as conn:  # approved complaints become drafts again
        assert conn.execute(text("SELECT status FROM complaints")).scalar() == "draft"


def test_migration_0006_adds_submission_tables_and_rules(tmp_path):
    import uuid

    from sqlalchemy import text
    from sqlalchemy.exc import IntegrityError

    url = f"sqlite:///{tmp_path / 'm6.db'}"
    cfg = _config(url)

    command.upgrade(cfg, "0005")
    engine = create_engine(url)
    assert not {"submissions", "submission_events"} & set(inspect(engine).get_table_names())
    before = _check_names(engine)

    uid, cid = uuid.uuid4().hex, uuid.uuid4().hex
    now = "2026-12-02 00:00:00"
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO users (id, is_active, created_at, updated_at) VALUES (:i, 1, :n, :n)"
            ),
            {"i": uid, "n": now},
        )
        conn.execute(
            text(
                "INSERT INTO complaints (id, user_id, status, approved_at, approved_hash, "
                "created_at, updated_at) VALUES (:c, :u, 'approved', :n, :h, :n, :n)"
            ),
            {"c": cid, "u": uid, "n": now, "h": "a" * 64},
        )

    command.upgrade(cfg, "head")
    engine = create_engine(url)
    assert {"submissions", "submission_events"} <= set(inspect(engine).get_table_names())
    assert {"ck_complaints_status_valid", "ck_complaints_nondraft_has_proof"} <= _check_names(
        engine
    )
    assert "ck_complaints_approved_has_proof" not in _check_names(engine)

    with engine.begin() as conn:  # the approved complaint survived untouched
        assert conn.execute(text("SELECT status FROM complaints")).scalar() == "approved"
        # 'submitted' is now allowed, and still needs the approval proof.
        conn.execute(text("UPDATE complaints SET status = 'submitted'"))
    with pytest.raises(IntegrityError), engine.begin() as conn:
        conn.execute(text("UPDATE complaints SET approved_hash = NULL"))

    command.downgrade(cfg, "0005")
    engine = create_engine(url)
    assert not {"submissions", "submission_events"} & set(inspect(engine).get_table_names())
    assert _check_names(engine) == before  # the exact earlier schema is back
    with engine.begin() as conn:  # submitted complaints go back to approved
        assert conn.execute(text("SELECT status FROM complaints")).scalar() == "approved"


def test_migration_0007_adds_reminders_and_rules(tmp_path):
    import uuid

    from sqlalchemy import text
    from sqlalchemy.exc import IntegrityError

    url = f"sqlite:///{tmp_path / 'm7.db'}"
    cfg = _config(url)

    command.upgrade(cfg, "0006")
    engine = create_engine(url)
    assert "reminders" not in set(inspect(engine).get_table_names())

    uid, cid, sid = uuid.uuid4().hex, uuid.uuid4().hex, uuid.uuid4().hex
    now = "2026-12-02 00:00:00"
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO users (id, is_active, created_at, updated_at) VALUES (:i, 1, :n, :n)"
            ),
            {"i": uid, "n": now},
        )
        conn.execute(
            text(
                "INSERT INTO complaints (id, user_id, status, approved_at, approved_hash, "
                "created_at, updated_at) VALUES (:c, :u, 'submitted', :n, :h, :n, :n)"
            ),
            {"c": cid, "u": uid, "n": now, "h": "a" * 64},
        )
        conn.execute(
            text(
                "INSERT INTO submissions (id, complaint_id, user_id, idempotency_key, status, "
                "reference, approved_hash, send_hash, recipient_id, recipient_name, "
                "recipient_email, attachment_manifest, sent_at, created_at, updated_at) VALUES "
                "(:s, :c, :u, 'key-00000001', 'sent', 'JA-1', :h, :h, 'r', 'R', 'r@example.org', "
                "'[]', :n, :n, :n)"
            ),
            {"s": sid, "c": cid, "u": uid, "n": now, "h": "a" * 64},
        )

    command.upgrade(cfg, "head")
    engine = create_engine(url)
    assert "reminders" in set(inspect(engine).get_table_names())

    def insert(level: int, status: str = "pending"):
        with engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO reminders (id, complaint_id, user_id, submission_id, level, "
                    "rule_id, authority_name, response_days, due_at, email_status, created_at, "
                    "updated_at) VALUES (:i, :c, :u, :s, :lv, 'r1', 'A', 15, :n, :st, :n, :n)"
                ),
                {"i": uuid.uuid4().hex, "c": cid, "u": uid, "s": sid, "lv": level, "n": now,
                 "st": status},
            )  # fmt: skip

    insert(1)
    insert(2)  # another level is a different reminder
    with pytest.raises(IntegrityError):
        insert(1)  # the same complaint and level can never be reminded twice
    with pytest.raises(IntegrityError):
        insert(3, status="bogus")
    with pytest.raises(IntegrityError):
        insert(0)

    command.downgrade(cfg, "0006")
    assert "reminders" not in set(inspect(create_engine(url)).get_table_names())
    with create_engine(url).begin() as conn:  # the submitted complaint is untouched
        assert conn.execute(text("SELECT status FROM complaints")).scalar() == "submitted"


def test_migration_0008_adds_escalations_and_levels(tmp_path):
    import uuid

    from sqlalchemy import text
    from sqlalchemy.exc import IntegrityError

    url = f"sqlite:///{tmp_path / 'm8.db'}"
    cfg = _config(url)

    command.upgrade(cfg, "0007")
    engine = create_engine(url)
    assert "escalations" not in set(inspect(engine).get_table_names())

    uid, cid, sid = uuid.uuid4().hex, uuid.uuid4().hex, uuid.uuid4().hex
    now, h = "2026-12-02 00:00:00", "a" * 64
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO users (id, is_active, created_at, updated_at) VALUES (:i, 1, :n, :n)"
            ),
            {"i": uid, "n": now},
        )
        conn.execute(
            text(
                "INSERT INTO complaints (id, user_id, status, approved_at, approved_hash, "
                "created_at, updated_at) VALUES (:c, :u, 'submitted', :n, :h, :n, :n)"
            ),
            {"c": cid, "u": uid, "n": now, "h": h},
        )
        conn.execute(
            text(
                "INSERT INTO submissions (id, complaint_id, user_id, idempotency_key, status, "
                "reference, approved_hash, send_hash, recipient_id, recipient_name, "
                "recipient_email, attachment_manifest, sent_at, created_at, updated_at) VALUES "
                "(:s, :c, :u, 'key-00000001', 'sent', 'JA-1', :h, :h, 'r', 'R', 'r@example.org', "
                "'[]', :n, :n, :n)"
            ),
            {"s": sid, "c": cid, "u": uid, "n": now, "h": h},
        )

    command.upgrade(cfg, "head")
    engine = create_engine(url)
    assert "escalations" in set(inspect(engine).get_table_names())
    with engine.begin() as conn:  # the existing submission became level 1 with no escalation
        row = conn.execute(text("SELECT level, escalation_id FROM submissions")).one()
    assert tuple(row) == (1, None)

    def escalation(level: int = 2, status: str = "draft", proof: bool = False) -> str:
        eid = uuid.uuid4().hex
        with engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO escalations (id, complaint_id, user_id, level, from_submission_id,"
                    " "
                    "status, approved_at, approved_hash, approved_facts, created_at, updated_at) "
                    "VALUES (:e, :c, :u, :lv, :s, :st, :at, :ah, :af, :n, :n)"
                ),
                {"e": eid, "c": cid, "u": uid, "lv": level, "s": sid, "st": status, "n": now,
                 "at": now if proof else None, "ah": h if proof else None,
                 "af": "{}" if proof else None},
            )  # fmt: skip
        return eid

    def submission(level: int, status: str, escalation_id: str | None) -> str:
        subid = uuid.uuid4().hex
        with engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO submissions (id, complaint_id, user_id, level, escalation_id, "
                    "idempotency_key, status, reference, approved_hash, send_hash, recipient_id, "
                    "recipient_name, recipient_email, attachment_manifest, sent_at, created_at, "
                    "updated_at) VALUES (:i, :c, :u, :lv, :e, :k, :st, :ref, :h, :h, 'r', 'R', "
                    "'r@example.org', '[]', :sent, :n, :n)"
                ),
                {"i": subid, "c": cid, "u": uid, "lv": level, "e": escalation_id,
                 "k": f"k-{subid}", "st": status, "ref": f"JA-{subid[:10]}", "h": h, "n": now,
                 "sent": now if status == "sent" else None},
            )  # fmt: skip
        return subid

    eid = escalation()
    with pytest.raises(IntegrityError):
        escalation()  # one escalation per complaint and level
    with pytest.raises(IntegrityError):
        escalation(level=1)
    with pytest.raises(IntegrityError):
        escalation(level=3, status="approved")  # no proof of approval
    escalation(level=3, status="approved", proof=True)

    with pytest.raises(IntegrityError):
        submission(2, "sent", None)  # an escalation message must point at an escalation
    with pytest.raises(IntegrityError):
        submission(1, "failed", eid)  # the first complaint cannot
    with pytest.raises(IntegrityError):
        submission(1, "pending", None)  # a second live level-1 row
    level2 = submission(2, "sent", eid)  # a live level-2 row next to the live level-1 row
    with pytest.raises(IntegrityError):
        submission(2, "pending", eid)
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO submission_events (id, submission_id, kind, source, created_at) "
                "VALUES (:i, :s, 'official_reply', 'citizen_reported', :n)"
            ),
            {"i": uuid.uuid4().hex, "s": level2, "n": now},
        )

    command.downgrade(cfg, "0007")
    engine = create_engine(url)
    inspector = inspect(engine)
    assert "escalations" not in set(inspector.get_table_names())
    assert {"level", "escalation_id"}.isdisjoint(
        c["name"] for c in inspector.get_columns("submissions")
    )
    with engine.begin() as conn:  # escalation data is removed; the first complaint is untouched
        assert conn.execute(text("SELECT COUNT(*) FROM submissions")).scalar() == 1
        assert conn.execute(text("SELECT COUNT(*) FROM submission_events")).scalar() == 0
        assert conn.execute(text("SELECT status FROM complaints")).scalar() == "submitted"
    command.upgrade(cfg, "head")  # and it can go up again
