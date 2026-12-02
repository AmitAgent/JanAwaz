from pathlib import Path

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
