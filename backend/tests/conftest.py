import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401
from app.db.base import Base


@pytest.fixture
def db():
    """In-memory SQLite session for fast tests (PostgreSQL is used in dev/prod)."""
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )

    @event.listens_for(engine, "connect")
    def _fk_on(dbapi_conn, _):
        dbapi_conn.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(engine)
    with Session(engine) as session:
        yield session
    engine.dispose()


@pytest.fixture(autouse=True)
def _fresh_address_limits():
    """The per-address login limiter is process-wide; every test starts with an empty one."""
    from app.core.security import auth_limiter

    auth_limiter.reset()
    yield
    auth_limiter.reset()
