from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app.jobs import send_reminders as job
from app.models import Reminder
from app.services import reminders as svc
from app.services.email_sender import ConsoleEmailSender
from tests import test_reminders as base

_submitted = base._submitted
env = base.env  # shared fixtures: pytest finds them by name in this module
storage = base.storage


class _Factory:
    def __init__(self, db):
        self.db = db

    def __call__(self):
        return self

    def __enter__(self):
        return self.db

    def __exit__(self, *exc):
        return False


def _far_future(monkeypatch):
    """Make 'now' 40 days later, so the 15-day rule has passed."""
    real = svc.send_due_reminders
    monkeypatch.setattr(
        svc,
        "send_due_reminders",
        lambda db, sender, **kw: real(db, sender, now=datetime.now(UTC) + timedelta(days=40), **kw),
    )
    monkeypatch.setattr(job, "send_due_reminders", svc.send_due_reminders)


def test_job_dry_run_prints_counts_and_changes_nothing(db, storage, env, monkeypatch, capsys):
    _submitted(db, storage)
    _far_future(monkeypatch)
    monkeypatch.setattr(job, "get_session_factory", lambda: _Factory(db))
    monkeypatch.setattr(job, "get_email_sender", lambda: ConsoleEmailSender())
    assert job.main(["--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "DRY RUN" in out and "would_remind: 1" in out
    assert list(db.scalars(select(Reminder))) == []


def test_job_creates_reminders_and_prints_only_counts(db, storage, env, monkeypatch, capsys):
    _submitted(db, storage)
    _far_future(monkeypatch)
    sender = ConsoleEmailSender()
    monkeypatch.setattr(job, "get_session_factory", lambda: _Factory(db))
    monkeypatch.setattr(job, "get_email_sender", lambda: sender)
    assert job.main([]) == 0
    out = capsys.readouterr().out
    assert "created: 1" in out and "email_sent: 1" in out
    assert "citizen@example.org" not in out and "sparks" not in out
    assert len(sender.outbox) == 1
    assert job.main([]) == 0  # a second run changes nothing
    assert len(sender.outbox) == 1 and len(list(db.scalars(select(Reminder)))) == 1


def test_job_without_a_working_email_sender_still_creates_the_notice(
    db,
    storage,
    env,
    monkeypatch,
    capsys,
):
    from fastapi import HTTPException

    def unavailable():
        raise HTTPException(status_code=503, detail="no")

    _submitted(db, storage)
    _far_future(monkeypatch)
    monkeypatch.setattr(job, "get_session_factory", lambda: _Factory(db))
    monkeypatch.setattr(job, "get_email_sender", unavailable)
    assert job.main([]) == 0
    assert "not available" in capsys.readouterr().out
    (r,) = db.scalars(select(Reminder))
    assert r.email_status == "skipped" and r.error_code == "email_unavailable"
