import io
import json
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.core.config import Settings
from app.models import AuditEvent, ContactMethod, Reminder, SubmissionEvent, User
from app.services import approval
from app.services import media as media_svc
from app.services import recipients as recipients_mod
from app.services import reminders as svc
from app.services import rules as rules_mod
from app.services import submission as submission_svc
from app.services.complaints import create_draft_complaint
from app.services.connections import link_connection
from app.services.email_sender import ConsoleEmailSender, EmailDeliveryError
from app.services.storage import LocalDiskStorage

MP4 = b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 64
SECRET = "The line to our house 4455 sparks every evening, call 9876500000"
TITLE = "No power since morning"
RECIPIENT = {
    "id": "sbpdcl-test",
    "discom": "SBPDCL",
    "categories": ["*"],
    "name": "SBPDCL Test Office",
    "email": "office@example.org",
    "official_source_url": "https://example.org/contact",
    "verified_on": "2026-12-02",
    "verified_by": "tester",
    "active": True,
}
RULE = {
    "id": "sbpdcl-l1",
    "discom": "SBPDCL",
    "categories": ["*"],
    "level": 1,
    "authority_name": "SBPDCL Grievance Cell",
    "response_days": 15,
    "official_source_url": "https://example.org/rules",
    "verified_on": "2026-12-02",
    "verified_by": "tester",
    "active": True,
}


@pytest.fixture
def storage(tmp_path):
    return LocalDiskStorage(tmp_path / "media")


@pytest.fixture
def env(tmp_path, monkeypatch):
    """One verified recipient (to submit) and one verified 15-day rule, both in temp files."""
    rec_path, rule_path = tmp_path / "recipients.json", tmp_path / "rules.json"
    rec_path.write_text(json.dumps({"recipients": [RECIPIENT]}))
    rule_path.write_text(json.dumps({"rules": [RULE]}))
    s = Settings(
        recipients_file=str(rec_path),
        rules_file=str(rule_path),
        email_reply_to="replies@janawaz.test",
    )
    for module in (submission_svc, recipients_mod, rules_mod, svc):
        monkeypatch.setattr(module, "get_settings", lambda: s)
    return SimpleNamespace(rules=rule_path)


class FailingSender:
    def __init__(self):
        self.calls = 0

    def send(self, message):
        self.calls += 1
        raise EmailDeliveryError("smtp_error: secret provider detail hunter2")


def _submitted(db, storage, *, email="citizen@example.org", verified=True, category="no_power"):
    """A complaint that was approved and sent. Returns (user, complaint, submission)."""
    user = User()
    db.add(user)
    db.commit()
    if email:
        db.add(ContactMethod(user_id=user.id, kind="email", value=email, is_verified=verified))
        db.commit()
    conn = link_connection(db, user_id=user.id, discom="SBPDCL", ca_number="AB12345")
    complaint = create_draft_complaint(
        db,
        user_id=user.id,
        connection_id=conn.id,
        category=category,
        title=TITLE,
        description=SECRET,
    )
    media_svc.add_media(
        db, storage, user_id=user.id, complaint_id=complaint.id, kind="video",
        stream=io.BytesIO(MP4), client_captured_at=datetime.now(UTC),
    )  # fmt: skip
    h = approval.review(db, user_id=user.id, complaint_id=complaint.id).review_hash
    approval.approve(db, user_id=user.id, complaint_id=complaint.id, review_hash=h)
    send_hash = submission_svc.preview(db, user_id=user.id, complaint_id=complaint.id).send_hash
    result = submission_svc.submit(
        db, ConsoleEmailSender(), storage, user_id=user.id, complaint_id=complaint.id,
        idempotency_key="key-00000001", send_hash=send_hash,
    )  # fmt: skip
    db.refresh(complaint)
    return user, complaint, result.submission


def _after(submission, days):
    sent = submission.sent_at
    sent = sent if sent.tzinfo else sent.replace(tzinfo=UTC)
    return sent + timedelta(days=days)


def _count(db, model) -> int:
    return len(list(db.scalars(select(model))))


def test_nothing_is_due_before_the_verified_time(db, storage, env):
    _, _, sub = _submitted(db, storage)
    run = svc.send_due_reminders(db, ConsoleEmailSender(), now=_after(sub, 14))
    assert (run.considered, run.not_due, run.created) == (1, 1, 0)
    assert _count(db, Reminder) == 0


def test_a_reminder_is_created_once_the_time_has_passed(db, storage, env):
    user, complaint, sub = _submitted(db, storage)
    sender = ConsoleEmailSender()
    run = svc.send_due_reminders(db, sender, now=_after(sub, 15))  # exactly due counts
    assert (run.created, run.email_sent) == (1, 1)
    (r,) = db.scalars(select(Reminder))
    assert (r.complaint_id, r.user_id, r.submission_id) == (complaint.id, user.id, sub.id)
    assert (r.level, r.rule_id, r.response_days) == (1, "sbpdcl-l1", 15)
    assert r.authority_name == "SBPDCL Grievance Cell"
    assert r.rule_source_url == "https://example.org/rules"
    assert r.rule_verified_on.isoformat() == "2026-12-02"
    assert r.email_status == "sent" and r.error_code is None
    assert r.provider_message_id and r.provider_message_id.startswith("console-")


def test_the_email_goes_to_the_citizen_and_not_to_the_authority(db, storage, env):
    _, _, sub = _submitted(db, storage)
    sender = ConsoleEmailSender()
    svc.send_due_reminders(db, sender, now=_after(sub, 20))
    (msg,) = sender.outbox
    assert msg.to == "citizen@example.org" and msg.to != "office@example.org"
    assert sub.reference in msg.subject and sub.reference in msg.text_body
    assert "https://example.org/rules" in msg.text_body
    assert "SBPDCL Grievance Cell" in msg.text_body
    assert "without your approval" in msg.text_body
    assert msg.reply_to == "replies@janawaz.test"
    assert not msg.attachments
    # The complaint text and title stay out of the reminder.
    assert SECRET not in msg.text_body and TITLE not in msg.text_body + msg.subject


def test_running_again_never_reminds_twice(db, storage, env):
    _, _, sub = _submitted(db, storage)
    sender = ConsoleEmailSender()
    now = _after(sub, 20)
    svc.send_due_reminders(db, sender, now=now)
    run = svc.send_due_reminders(db, sender, now=now + timedelta(days=30))
    assert (run.already_reminded, run.created) == (1, 0)
    assert len(sender.outbox) == 1 and _count(db, Reminder) == 1


def test_dry_run_writes_and_sends_nothing(db, storage, env):
    _, complaint, sub = _submitted(db, storage)
    sender = ConsoleEmailSender()
    audits = _count(db, AuditEvent)
    run = svc.send_due_reminders(db, sender, now=_after(sub, 20), dry_run=True)
    assert run.would_remind == [complaint.id] and run.created == 0
    assert _count(db, Reminder) == 0 and not sender.outbox and _count(db, AuditEvent) == audits


def test_no_rule_means_no_reminder(db, storage, env):
    env.rules.write_text(json.dumps({"rules": []}))
    _, _, sub = _submitted(db, storage)
    run = svc.send_due_reminders(db, ConsoleEmailSender(), now=_after(sub, 400))
    assert (run.no_rule, run.created) == (1, 0) and _count(db, Reminder) == 0


def test_a_rule_for_another_category_does_not_apply(db, storage, env):
    env.rules.write_text(json.dumps({"rules": [{**RULE, "categories": ["billing"]}]}))
    _, _, sub = _submitted(db, storage)  # a no_power complaint
    run = svc.send_due_reminders(db, ConsoleEmailSender(), now=_after(sub, 400))
    assert (run.no_rule, run.created) == (1, 0)


def test_a_tie_between_rules_means_no_reminder(db, storage, env):
    env.rules.write_text(json.dumps({"rules": [RULE, {**RULE, "id": "other", "response_days": 3}]}))
    _, _, sub = _submitted(db, storage)
    run = svc.send_due_reminders(db, ConsoleEmailSender(), now=_after(sub, 400))
    assert (run.no_rule, run.created) == (1, 0)


def test_complaints_that_were_not_sent_are_never_reminded(db, storage, env):
    user = User()
    db.add(user)
    db.commit()
    conn = link_connection(db, user_id=user.id, discom="SBPDCL", ca_number="AB12345")
    create_draft_complaint(
        db, user_id=user.id, connection_id=conn.id, category="no_power", title=TITLE,
        description=SECRET,
    )  # fmt: skip
    run = svc.send_due_reminders(
        db, ConsoleEmailSender(), now=datetime.now(UTC) + timedelta(days=400)
    )
    assert run.considered == 0 and _count(db, Reminder) == 0


def test_a_recorded_official_reply_stops_the_reminder(db, storage, env):
    user, complaint, sub = _submitted(db, storage)
    submission_svc.record_citizen_event(
        db, user_id=user.id, complaint_id=complaint.id, kind="official_reply"
    )
    run = svc.send_due_reminders(db, ConsoleEmailSender(), now=_after(sub, 20))
    assert (run.replied, run.created) == (1, 0) and _count(db, Reminder) == 0


def test_an_acknowledgement_alone_is_not_a_response(db, storage, env):
    user, complaint, sub = _submitted(db, storage)
    submission_svc.record_citizen_event(
        db, user_id=user.id, complaint_id=complaint.id, kind="official_acknowledged"
    )
    assert _count(db, SubmissionEvent) == 1
    run = svc.send_due_reminders(db, ConsoleEmailSender(), now=_after(sub, 20))
    assert run.created == 1


def test_a_citizen_without_a_verified_email_still_gets_the_notice(db, storage, env):
    _, _, sub = _submitted(db, storage, email=None)
    sender = ConsoleEmailSender()
    run = svc.send_due_reminders(db, sender, now=_after(sub, 20))
    (r,) = db.scalars(select(Reminder))
    assert (run.created, run.email_skipped) == (1, 1) and not sender.outbox
    assert (r.email_status, r.error_code) == ("skipped", "no_verified_email")


def test_an_unverified_email_is_not_used(db, storage, env):
    _, _, sub = _submitted(db, storage, verified=False)
    sender = ConsoleEmailSender()
    svc.send_due_reminders(db, sender, now=_after(sub, 20))
    (r,) = db.scalars(select(Reminder))
    assert not sender.outbox and r.error_code == "no_verified_email"


def test_without_an_email_sender_the_notice_is_still_created(db, storage, env):
    _, _, sub = _submitted(db, storage)
    run = svc.send_due_reminders(db, None, now=_after(sub, 20))
    (r,) = db.scalars(select(Reminder))
    assert run.created == 1 and (r.email_status, r.error_code) == ("skipped", "email_unavailable")


def test_a_failed_email_keeps_the_notice_and_is_not_retried(db, storage, env):
    _, _, sub = _submitted(db, storage)
    sender = FailingSender()
    now = _after(sub, 20)
    run = svc.send_due_reminders(db, sender, now=now)
    (r,) = db.scalars(select(Reminder))
    assert (run.created, run.email_failed) == (1, 1)
    assert (r.email_status, r.error_code) == ("failed", "email_error")
    svc.send_due_reminders(db, sender, now=now)
    assert sender.calls == 1  # never a second attempt, so never a duplicate
    audit = db.scalar(select(AuditEvent).where(AuditEvent.action == "reminder.email_failed"))
    assert "hunter2" not in str(audit.event_metadata) and "hunter2" not in str(r.error_code)


def test_audit_events_never_hold_complaint_text_or_addresses(db, storage, env):
    _, _, sub = _submitted(db, storage)
    svc.send_due_reminders(db, ConsoleEmailSender(), now=_after(sub, 20))
    events = list(db.scalars(select(AuditEvent).where(AuditEvent.action.like("reminder.%"))))
    assert [e.action for e in events] == ["reminder.created", "reminder.email_sent"]
    for e in events:
        text = str(e.event_metadata)
        assert SECRET not in text and TITLE not in text and "citizen@example.org" not in text


def test_the_database_allows_only_one_reminder_per_complaint_and_level(db, storage, env):
    user, complaint, sub = _submitted(db, storage)
    svc.send_due_reminders(db, None, now=_after(sub, 20))
    (first,) = db.scalars(select(Reminder))
    db.add(
        Reminder(
            complaint_id=complaint.id, user_id=user.id, submission_id=sub.id, level=1,
            rule_id="x", authority_name="A", response_days=1, due_at=first.due_at,
            email_status="pending",
        )
    )  # fmt: skip
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()


def test_list_reminders_shows_only_your_own(db, storage, env):
    user, complaint, sub = _submitted(db, storage)
    svc.send_due_reminders(db, None, now=_after(sub, 20))
    (view,) = svc.list_reminders(db, user_id=user.id)
    assert view.reference == sub.reference and view.reminder.complaint_id == complaint.id
    assert len(svc.list_reminders(db, user_id=user.id, complaint_id=complaint.id)) == 1

    other = User()
    db.add(other)
    db.commit()
    assert svc.list_reminders(db, user_id=other.id) == []
    with pytest.raises(svc.ComplaintNotFound):
        svc.list_reminders(db, user_id=other.id, complaint_id=complaint.id)
