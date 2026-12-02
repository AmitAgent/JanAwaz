import io
import json
import uuid
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.core.config import Settings
from app.models import AuditEvent, MediaAsset, Submission, SubmissionEvent, User
from app.services import approval
from app.services import complaints as complaints_svc
from app.services import media as media_svc
from app.services import recipients as recipients_mod
from app.services import submission as svc
from app.services.complaints import create_draft_complaint
from app.services.connections import link_connection
from app.services.email_sender import ConsoleEmailSender, EmailDeliveryError
from app.services.storage import LocalDiskStorage

MP4 = b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 64
PDF = b"%PDF-1.7\n" + b"x" * 64
SECRET = "The line to our house 4455 sparks every evening, call 9876500000"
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
KEY = "key-00000001"


@pytest.fixture
def storage(tmp_path):
    return LocalDiskStorage(tmp_path / "media")


@pytest.fixture
def env(tmp_path, monkeypatch):
    """A recipients file with one verified SBPDCL office, and settings pointing at it."""
    path = tmp_path / "recipients.json"
    path.write_text(json.dumps({"recipients": [RECIPIENT]}))

    def use(**kw):
        s = Settings(recipients_file=str(path), email_reply_to="replies@janawaz.test", **kw)
        monkeypatch.setattr(svc, "get_settings", lambda: s)
        monkeypatch.setattr(recipients_mod, "get_settings", lambda: s)

    use()
    return SimpleNamespace(path=path, use=use)


class FailingSender:
    def __init__(self, error: Exception):
        self.error, self.calls = error, 0

    def send(self, message):
        self.calls += 1
        raise self.error


def _approved(db, storage, *, document=True):
    user = User()
    db.add(user)
    db.commit()
    conn = link_connection(db, user_id=user.id, discom="SBPDCL", ca_number="AB12345")
    complaint = create_draft_complaint(
        db,
        user_id=user.id,
        connection_id=conn.id,
        category="no_power",
        title="No power since morning",
        description=SECRET,
    )
    media_svc.add_media(
        db,
        storage,
        user_id=user.id,
        complaint_id=complaint.id,
        kind="video",
        stream=io.BytesIO(MP4),
        client_captured_at=datetime.now(UTC),
    )
    if document:
        media_svc.add_media(
            db, storage, user_id=user.id, complaint_id=complaint.id, kind="document",
            stream=io.BytesIO(PDF),
        )  # fmt: skip
    h = approval.review(db, user_id=user.id, complaint_id=complaint.id).review_hash
    approval.approve(db, user_id=user.id, complaint_id=complaint.id, review_hash=h)
    return user, complaint


def _hash(db, user, complaint) -> str:
    return svc.preview(db, user_id=user.id, complaint_id=complaint.id).send_hash


def _send(db, sender, storage, user, complaint, *, key=KEY, send_hash=None):
    return svc.submit(
        db,
        sender,
        storage,
        user_id=user.id,
        complaint_id=complaint.id,
        idempotency_key=key,
        send_hash=send_hash or _hash(db, user, complaint),
    )


def _count(db, model) -> int:
    return len(list(db.scalars(select(model))))


# ---------- preview ----------


def test_preview_of_an_approved_complaint_is_ready(db, storage, env):
    user, complaint = _approved(db, storage)
    p = svc.preview(db, user_id=user.id, complaint_id=complaint.id)
    assert p.can_submit and p.blockers == []
    assert p.recipient.email == "office@example.org" and len(p.send_hash) == 64
    assert [(a["kind"], a["attached"]) for a in p.manifest] == [
        ("document", True),
        ("video", False),  # a video is far too large to email: listed, not attached
    ]


def test_preview_of_a_draft_says_it_is_not_approved(db, storage, env):
    user, complaint = _approved(db, storage)
    approval.reopen(db, user_id=user.id, complaint_id=complaint.id)
    p = svc.preview(db, user_id=user.id, complaint_id=complaint.id)
    assert not p.can_submit and "not_approved" in p.blockers


def test_preview_without_a_verified_recipient_is_blocked(db, storage, env):
    user, complaint = _approved(db, storage)
    env.path.write_text(json.dumps({"recipients": []}))
    p = svc.preview(db, user_id=user.id, complaint_id=complaint.id)
    assert p.recipient is None and p.send_hash is None
    assert p.blockers == ["no_verified_recipient"]


def test_preview_is_private(db, storage, env):
    _, complaint = _approved(db, storage)
    other = User()
    db.add(other)
    db.commit()
    with pytest.raises(svc.ComplaintNotFound):
        svc.preview(db, user_id=other.id, complaint_id=complaint.id)


# ---------- the happy path ----------


def test_submit_sends_one_email_and_records_everything(db, storage, env):
    user, complaint = _approved(db, storage)
    sender = ConsoleEmailSender()

    result = _send(db, sender, storage, user, complaint)

    assert not result.replayed
    s = result.submission
    assert s.status == "sent" and s.sent_at is not None and s.provider == "console"
    assert s.reference.startswith("JA-") and s.recipient_email == "office@example.org"
    assert s.recipient_source_url == "https://example.org/contact"
    assert s.approved_hash == complaint.approved_hash
    db.refresh(complaint)
    assert complaint.status == "submitted"

    (mail,) = sender.outbox
    assert mail.to == "office@example.org" and mail.reply_to == "replies@janawaz.test"
    assert s.reference in mail.subject and s.reference in mail.text_body
    assert SECRET in mail.text_body and "AB12345" in mail.text_body and "SBPDCL" in mail.text_body
    assert "independent" in mail.text_body  # says who JanAwaz is, and who the complainant is
    (att,) = mail.attachments  # the bill is attached, the video is only listed
    assert att.filename == "document-1.pdf" and att.data == PDF
    assert "video" in mail.text_body and "not attached" in mail.text_body

    actions = [e.action for e in db.scalars(select(AuditEvent).order_by(AuditEvent.created_at))]
    assert "submission.attempted" in actions and "submission.sent" in actions


def test_audit_events_never_hold_the_complaint_text(db, storage, env):
    user, complaint = _approved(db, storage)
    _send(db, ConsoleEmailSender(), storage, user, complaint)
    for e in db.scalars(select(AuditEvent).where(AuditEvent.action.like("submission.%"))):
        assert SECRET not in str(e.event_metadata) and "9876500000" not in str(e.event_metadata)


def test_a_title_cannot_inject_email_headers(db, storage, env):
    user, complaint = _approved(db, storage)
    approval.reopen(db, user_id=user.id, complaint_id=complaint.id)
    complaints_svc.update_draft_complaint(
        db,
        user_id=user.id,
        complaint_id=complaint.id,
        changes={"title": "Power cut\r\nBcc: evil@example.org"},
    )
    h = approval.review(db, user_id=user.id, complaint_id=complaint.id).review_hash
    approval.approve(db, user_id=user.id, complaint_id=complaint.id, review_hash=h)
    sender = ConsoleEmailSender()
    _send(db, sender, storage, user, complaint)
    subject = sender.outbox[0].subject
    assert "\n" not in subject and "\r" not in subject


def test_attachment_cap_lists_but_does_not_attach_big_documents(db, storage, env):
    env.use(email_max_attachment_bytes=10)
    user, complaint = _approved(db, storage)
    sender = ConsoleEmailSender()
    _send(db, sender, storage, user, complaint)
    assert sender.outbox[0].attachments == ()
    s = db.scalar(select(Submission))
    assert [a["attached"] for a in s.attachment_manifest] == [False, False]


# ---------- idempotency ----------


def test_same_key_never_sends_twice(db, storage, env):
    user, complaint = _approved(db, storage)
    sender = ConsoleEmailSender()
    h = _hash(db, user, complaint)

    first = _send(db, sender, storage, user, complaint, send_hash=h)
    again = _send(db, sender, storage, user, complaint, send_hash=h)

    assert not first.replayed and again.replayed
    assert again.submission.id == first.submission.id
    assert len(sender.outbox) == 1 and _count(db, Submission) == 1


def test_a_new_key_after_success_is_refused_and_sends_nothing(db, storage, env):
    user, complaint = _approved(db, storage)
    sender = ConsoleEmailSender()
    _send(db, sender, storage, user, complaint)
    with pytest.raises(svc.AlreadySubmitted):
        _send(db, sender, storage, user, complaint, key="key-00000002")
    assert len(sender.outbox) == 1


def test_a_key_reused_for_a_different_confirmation_is_refused(db, storage, env):
    user, complaint = _approved(db, storage)
    sender = ConsoleEmailSender()
    _send(db, sender, storage, user, complaint)
    with pytest.raises(svc.IdempotencyKeyReused):
        _send(db, sender, storage, user, complaint, send_hash="f" * 64)
    assert len(sender.outbox) == 1


@pytest.mark.parametrize("key", ["", "short", "has space in it", "x" * 129, "bad/slash/key1"])
def test_bad_idempotency_keys_are_refused(db, storage, env, key):
    user, complaint = _approved(db, storage)
    sender = ConsoleEmailSender()
    with pytest.raises(svc.InvalidIdempotencyKey):
        _send(db, sender, storage, user, complaint, key=key)
    assert sender.outbox == []


# ---------- the citizen confirms exactly what is sent ----------


def test_wrong_send_hash_sends_nothing(db, storage, env):
    user, complaint = _approved(db, storage)
    sender = ConsoleEmailSender()
    with pytest.raises(svc.SendChanged):
        _send(db, sender, storage, user, complaint, send_hash="0" * 64)
    assert sender.outbox == [] and _count(db, Submission) == 0
    db.refresh(complaint)
    assert complaint.status == "approved"


def test_recipient_changed_after_the_citizen_looked_sends_nothing(db, storage, env):
    user, complaint = _approved(db, storage)
    seen = _hash(db, user, complaint)
    env.path.write_text(
        json.dumps({"recipients": [{**RECIPIENT, "email": "someone-else@example.org"}]})
    )
    sender = ConsoleEmailSender()
    with pytest.raises(svc.SendChanged):
        _send(db, sender, storage, user, complaint, send_hash=seen)
    assert sender.outbox == []


def test_no_verified_recipient_sends_nothing_and_stores_nothing(db, storage, env):
    user, complaint = _approved(db, storage)
    seen = _hash(db, user, complaint)
    env.path.write_text(json.dumps({"recipients": []}))
    sender = ConsoleEmailSender()
    with pytest.raises(recipients_mod.RecipientUnavailable):
        _send(db, sender, storage, user, complaint, send_hash=seen)
    assert sender.outbox == [] and _count(db, Submission) == 0


# ---------- only approved complaints, re-checked at send time ----------


def test_a_draft_cannot_be_submitted(db, storage, env):
    user, complaint = _approved(db, storage)
    seen = _hash(db, user, complaint)
    approval.reopen(db, user_id=user.id, complaint_id=complaint.id)
    sender = ConsoleEmailSender()
    with pytest.raises(svc.NotApproved):
        _send(db, sender, storage, user, complaint, send_hash=seen)
    assert sender.outbox == []


def test_content_changed_behind_the_approval_is_refused(db, storage, env):
    user, complaint = _approved(db, storage)
    seen = _hash(db, user, complaint)
    complaint.description = "Something the citizen never approved " * 2
    db.commit()  # a write that bypasses the service rules
    sender = ConsoleEmailSender()
    with pytest.raises(svc.ApprovalOutdated):
        _send(db, sender, storage, user, complaint, send_hash=seen)
    assert sender.outbox == []


def test_evidence_is_checked_again_at_submission(db, storage, env):
    user, complaint = _approved(db, storage)
    seen = _hash(db, user, complaint)
    for m in db.scalars(select(MediaAsset).where(MediaAsset.kind == "video")).all():
        db.delete(m)
    db.commit()
    sender = ConsoleEmailSender()
    with pytest.raises(svc.NotReady) as err:
        _send(db, sender, storage, user, complaint, send_hash=seen)
    assert "evidence" in err.value.missing and sender.outbox == []


def test_another_users_complaint_is_not_found(db, storage, env):
    user, complaint = _approved(db, storage)
    other = User()
    db.add(other)
    db.commit()
    with pytest.raises(svc.ComplaintNotFound):
        svc.submit(
            db, ConsoleEmailSender(), storage, user_id=other.id, complaint_id=complaint.id,
            idempotency_key=KEY, send_hash="0" * 64,
        )  # fmt: skip


def test_a_submitted_complaint_is_locked_for_good(db, storage, env):
    user, complaint = _approved(db, storage)
    _send(db, ConsoleEmailSender(), storage, user, complaint)

    with pytest.raises(approval.NotApproved):  # cannot be reopened after it was sent
        approval.reopen(db, user_id=user.id, complaint_id=complaint.id)
    with pytest.raises(complaints_svc.ComplaintNotEditable):
        complaints_svc.update_draft_complaint(
            db, user_id=user.id, complaint_id=complaint.id, changes={"title": "A different title"}
        )
    with pytest.raises(media_svc.ComplaintLocked):
        media_svc.add_media(
            db, storage, user_id=user.id, complaint_id=complaint.id, kind="document",
            stream=io.BytesIO(PDF),
        )  # fmt: skip
    with pytest.raises(approval.NotADraft):
        approval.approve(db, user_id=user.id, complaint_id=complaint.id, review_hash="0" * 64)


# ---------- failures ----------


def test_provider_failure_is_recorded_and_can_be_retried_with_a_new_key(db, storage, env):
    user, complaint = _approved(db, storage)
    h = _hash(db, user, complaint)
    failing = FailingSender(EmailDeliveryError("smtp_error"))

    with pytest.raises(svc.SubmissionFailed) as err:
        _send(db, failing, storage, user, complaint, send_hash=h)

    failed = err.value.submission
    assert failed.status == "failed" and failed.error_code == "smtp_error"
    assert failed.sent_at is None
    db.refresh(complaint)
    assert complaint.status == "approved"  # not marked submitted

    # The same key just shows the stored failure; it does not try again.
    again = _send(db, failing, storage, user, complaint, send_hash=h)
    assert again.replayed and again.submission.status == "failed" and failing.calls == 1

    # A new key is a deliberate retry.
    sender = ConsoleEmailSender()
    ok = _send(db, sender, storage, user, complaint, key="key-00000002", send_hash=h)
    assert ok.submission.status == "sent" and len(sender.outbox) == 1
    assert [s.status for s in db.scalars(select(Submission).order_by(Submission.created_at))] == [
        "failed",
        "sent",
    ]


def test_an_unexpected_sender_error_is_also_recorded_as_failed(db, storage, env):
    user, complaint = _approved(db, storage)
    with pytest.raises(svc.SubmissionFailed) as err:
        _send(db, FailingSender(RuntimeError("secret provider detail")), storage, user, complaint)
    assert err.value.submission.error_code == "unexpected_error"
    audit = db.scalar(select(AuditEvent).where(AuditEvent.action == "submission.failed"))
    assert "secret provider detail" not in str(audit.event_metadata)


def test_a_pending_submission_blocks_another_one(db, storage, env):
    user, complaint = _approved(db, storage)
    h = _hash(db, user, complaint)
    p = svc.preview(db, user_id=user.id, complaint_id=complaint.id)
    db.add(_row(complaint, user, status="pending", key="key-earlier-1", p=p))
    db.commit()  # e.g. the server stopped between "pending" and the provider's answer
    sender = ConsoleEmailSender()
    with pytest.raises(svc.SubmissionInProgress):
        _send(db, sender, storage, user, complaint, key="key-00000002", send_hash=h)
    assert sender.outbox == []  # it never risks a second email


def test_hourly_limit_counts_failed_attempts(db, storage, env):
    env.use(submission_max_per_hour=1)
    user, complaint = _approved(db, storage)
    h = _hash(db, user, complaint)
    with pytest.raises(svc.SubmissionFailed):
        _send(db, FailingSender(EmailDeliveryError()), storage, user, complaint, send_hash=h)
    sender = ConsoleEmailSender()
    with pytest.raises(svc.RateLimited):
        _send(db, sender, storage, user, complaint, key="key-00000002", send_hash=h)
    assert sender.outbox == []


# ---------- acknowledgements ----------


def test_delivery_is_not_acknowledgement(db, storage, env):
    user, complaint = _approved(db, storage)
    s = _send(db, ConsoleEmailSender(), storage, user, complaint).submission

    svc.record_provider_event(db, submission_id=s.id, kind="delivered")
    (view,) = svc.list_submissions(db, user_id=user.id, complaint_id=complaint.id)
    assert [e.kind for e in view.events] == ["delivered"]
    assert not view.acknowledged and not view.delivery_problem


def test_a_bounce_is_flagged(db, storage, env):
    user, complaint = _approved(db, storage)
    s = _send(db, ConsoleEmailSender(), storage, user, complaint).submission
    svc.record_provider_event(db, submission_id=s.id, kind="bounced")
    (view,) = svc.list_submissions(db, user_id=user.id, complaint_id=complaint.id)
    assert view.delivery_problem and not view.acknowledged


def test_citizen_reported_acknowledgement_is_stored_as_citizen_reported(db, storage, env):
    user, complaint = _approved(db, storage)
    _send(db, ConsoleEmailSender(), storage, user, complaint)

    svc.record_citizen_event(
        db,
        user_id=user.id,
        complaint_id=complaint.id,
        kind="official_acknowledged",
        official_reference="BR/2026/998877",
        note="Got an SMS from the office",
    )

    (view,) = svc.list_submissions(db, user_id=user.id, complaint_id=complaint.id)
    assert view.acknowledged
    (event,) = view.events
    assert event.source == "citizen_reported" and event.official_reference == "BR/2026/998877"
    audit = db.scalar(select(AuditEvent).where(AuditEvent.action == "submission.event_recorded"))
    assert "BR/2026/998877" not in str(audit.event_metadata)
    assert "SMS" not in str(audit.event_metadata)


def test_an_official_reply_alone_is_not_an_acknowledgement(db, storage, env):
    user, complaint = _approved(db, storage)
    _send(db, ConsoleEmailSender(), storage, user, complaint)
    svc.record_citizen_event(
        db,
        user_id=user.id,
        complaint_id=complaint.id,
        kind="official_reply",
        note="They wrote back",
    )
    (view,) = svc.list_submissions(db, user_id=user.id, complaint_id=complaint.id)
    assert not view.acknowledged


def test_nothing_to_acknowledge_before_sending(db, storage, env):
    user, complaint = _approved(db, storage)
    with pytest.raises(svc.NoSentSubmission):
        svc.record_citizen_event(
            db, user_id=user.id, complaint_id=complaint.id, kind="official_acknowledged"
        )
    with pytest.raises(svc.NoSentSubmission):
        svc.record_provider_event(db, submission_id=uuid.uuid4(), kind="delivered")


def test_citizens_cannot_record_provider_style_events(db, storage, env):
    user, complaint = _approved(db, storage)
    _send(db, ConsoleEmailSender(), storage, user, complaint)
    with pytest.raises(svc.SubmissionError):
        svc.record_citizen_event(db, user_id=user.id, complaint_id=complaint.id, kind="delivered")


def test_another_user_cannot_see_or_report(db, storage, env):
    user, complaint = _approved(db, storage)
    _send(db, ConsoleEmailSender(), storage, user, complaint)
    other = User()
    db.add(other)
    db.commit()
    with pytest.raises(svc.ComplaintNotFound):
        svc.list_submissions(db, user_id=other.id, complaint_id=complaint.id)
    with pytest.raises(svc.ComplaintNotFound):
        svc.record_citizen_event(
            db, user_id=other.id, complaint_id=complaint.id, kind="official_acknowledged"
        )


# ---------- database rules ----------


def _row(complaint, user, *, status, key, p):
    return Submission(
        complaint_id=complaint.id,
        user_id=user.id,
        idempotency_key=key,
        status=status,
        reference="JA-" + uuid.uuid4().hex[:12].upper(),
        approved_hash=complaint.approved_hash,
        send_hash="a" * 64,
        recipient_id=p.recipient.id,
        recipient_name=p.recipient.name,
        recipient_email=p.recipient.email,
        attachment_manifest=p.manifest,
        sent_at=datetime.now(UTC) if status == "sent" else None,
    )


def test_database_allows_only_one_live_submission_per_complaint(db, storage, env):
    user, complaint = _approved(db, storage)
    p = svc.preview(db, user_id=user.id, complaint_id=complaint.id)
    db.add(_row(complaint, user, status="failed", key="key-failed-01", p=p))
    db.add(_row(complaint, user, status="failed", key="key-failed-02", p=p))
    db.add(_row(complaint, user, status="sent", key="key-sent-0001", p=p))
    db.commit()  # any number of failed attempts, and one live one
    db.add(_row(complaint, user, status="pending", key="key-pending-1", p=p))
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()


def test_database_refuses_sent_without_a_time(db, storage, env):
    user, complaint = _approved(db, storage)
    p = svc.preview(db, user_id=user.id, complaint_id=complaint.id)
    row = _row(complaint, user, status="sent", key="key-sent-0001", p=p)
    row.sent_at = None
    db.add(row)
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()


def test_database_refuses_submitted_without_approval_proof(db):
    user = User()
    db.add(user)
    db.commit()
    complaint = create_draft_complaint(db, user_id=user.id)
    complaint.status = "submitted"
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()


def test_database_refuses_unknown_event_kinds(db, storage, env):
    user, complaint = _approved(db, storage)
    s = _send(db, ConsoleEmailSender(), storage, user, complaint).submission
    db.add(SubmissionEvent(submission_id=s.id, kind="resolved", source="provider"))
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()
