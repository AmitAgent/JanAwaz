"""Submitting an approved complaint (Phase 6).

Rules this module turns into code:

- Only an `approved` complaint can be sent, and only to a verified official recipient.
- The citizen confirms the exact complaint AND recipient: `preview()` returns a `send_hash`;
  `submit()` only works with that same hash plus an idempotency key. If the content, recipient
  or attachments changed since the citizen looked, nothing is sent.
- Everything is re-checked at send time (readiness, evidence, and that the content still matches
  the hash the citizen approved).
- Idempotent: the same key returns the stored result and never sends twice. A `pending` row is
  committed BEFORE sending, and only one live (pending or sent) submission can exist per complaint,
  so a crash or a double click can never produce a silent duplicate.
- `sent` means the email provider accepted the message. The authority's acknowledgement is a
  separate, later fact (`SubmissionEvent`), and today only the citizen can report it.
- AI never calls any of this.
"""

import hashlib
import json
import re
import secrets
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import AuditEvent, Complaint, MediaAsset, Submission, SubmissionEvent
from app.services import approval
from app.services.audit import record_audit_event
from app.services.email_sender import (
    Attachment,
    EmailDeliveryError,
    EmailSender,
    OutgoingEmail,
)
from app.services.recipients import Recipient, RecipientUnavailable, resolve_recipient
from app.services.storage import MediaStorage

HASH_VERSION = 1
KEY_RE = re.compile(r"^[A-Za-z0-9._:-]{8,128}$")
EXTENSIONS = {"application/pdf": "pdf", "image/jpeg": "jpg", "image/png": "png"}
CITIZEN_EVENT_KINDS = ("official_acknowledged", "official_reply")
PROVIDER_EVENT_KINDS = ("delivered", "bounced")
MAX_NOTE_CHARS = 1000


class SubmissionError(Exception):
    """Base class for submission problems the API maps to HTTP errors."""


class ComplaintNotFound(SubmissionError):
    """No such complaint for this user (also used for other users': no leaking)."""


class InvalidIdempotencyKey(SubmissionError):
    pass


class IdempotencyKeyReused(SubmissionError):
    """The same key was used earlier for a different confirmation."""


class NotApproved(SubmissionError):
    """Only an approved complaint can be sent."""


class AlreadySubmitted(SubmissionError):
    pass


class NotReady(SubmissionError):
    def __init__(self, missing: list[str]):
        super().__init__("The complaint is not ready to send")
        self.missing = missing


class ApprovalOutdated(SubmissionError):
    """The content no longer matches what the citizen approved."""


class SendChanged(SubmissionError):
    """The recipient, content or attachments changed after the citizen looked."""


class SubmissionInProgress(SubmissionError):
    """A pending or sent submission already exists for this complaint."""


class RateLimited(SubmissionError):
    def __init__(self, retry_after: int = 3600):
        super().__init__("Too many submission attempts. Please try again later")
        self.retry_after = retry_after


class SubmissionFailed(SubmissionError):
    """The provider did not accept the message. The attempt is stored as `failed`."""

    def __init__(self, submission: Submission):
        super().__init__("The complaint could not be sent")
        self.submission = submission


class NoSentSubmission(SubmissionError):
    """Nothing has been sent for this complaint yet."""


@dataclass
class Preview:
    complaint: Complaint
    recipient: Recipient | None
    manifest: list[dict]
    send_hash: str | None
    blockers: list[str]

    @property
    def can_submit(self) -> bool:
        return not self.blockers


@dataclass
class SubmitResult:
    submission: Submission
    replayed: bool


@dataclass
class SubmissionView:
    submission: Submission
    events: list[SubmissionEvent] = field(default_factory=list)

    @property
    def acknowledged(self) -> bool:
        return any(e.kind == "official_acknowledged" for e in self.events)

    @property
    def delivery_problem(self) -> bool:
        return any(e.kind == "bounced" for e in self.events)


# ---------- helpers ----------


def _own_complaint(
    db: Session, *, user_id: uuid.UUID, complaint_id: uuid.UUID, lock: bool = False
) -> Complaint:
    stmt = select(Complaint).where(Complaint.id == complaint_id, Complaint.user_id == user_id)
    if lock:
        stmt = stmt.with_for_update()
    complaint = db.scalar(stmt)
    if complaint is None:
        raise ComplaintNotFound("Complaint not found")
    return complaint


def _plan_attachments(media: list[MediaAsset], cap: int) -> list[dict]:
    """The manifest of everything on file, saying which files go in the email.

    Only documents (bills, photos of documents) are attached, and only while the total stays under
    `cap`. Videos and audio are far too large for email: they are listed with their hash but not
    attached. The order is fixed (kind, hash) so the plan, and the hash over it, is stable.
    """
    manifest: list[dict] = []
    used = 0
    for m in sorted(media, key=lambda m: (m.kind, m.sha256)):
        attach = m.kind == "document" and used + m.size_bytes <= cap
        if attach:
            used += m.size_bytes
        manifest.append(
            {
                "kind": m.kind,
                "content_type": m.content_type,
                "size_bytes": m.size_bytes,
                "sha256": m.sha256,
                "attached": attach,
            }
        )
    return manifest


def _send_hash(approved_hash: str, recipient: Recipient, manifest: list[dict]) -> str:
    payload = {
        "v": HASH_VERSION,
        "approved_hash": approved_hash,
        "recipient_id": recipient.id,
        "recipient_email": recipient.email,
        "manifest": manifest,
    }
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _inspect(db: Session, *, user_id: uuid.UUID, complaint_id: uuid.UUID) -> Preview:
    complaint = _own_complaint(db, user_id=user_id, complaint_id=complaint_id)
    review = approval.review(db, user_id=user_id, complaint_id=complaint_id)
    blockers: list[str] = []
    if complaint.status == "submitted":
        blockers.append("already_submitted")
    elif complaint.status != "approved":
        blockers.append("not_approved")
    blockers.extend(review.missing)
    if complaint.status != "draft" and review.review_hash != complaint.approved_hash:
        blockers.append("approval_outdated")

    recipient: Recipient | None = None
    send_hash: str | None = None
    manifest = _plan_attachments(review.media, get_settings().email_max_attachment_bytes)
    if review.connection is not None and complaint.category:
        try:
            recipient = resolve_recipient(
                discom=review.connection.discom, category=complaint.category
            )
        except RecipientUnavailable:
            blockers.append("no_verified_recipient")
    if recipient is not None and complaint.approved_hash:
        send_hash = _send_hash(complaint.approved_hash, recipient, manifest)
    live = db.scalar(
        select(Submission.id).where(
            Submission.complaint_id == complaint.id,
            Submission.level == 1,
            Submission.status.in_(("pending", "sent")),
        )
    )
    if live and "already_submitted" not in blockers:
        blockers.append("submission_in_progress")
    return Preview(complaint, recipient, manifest, send_hash, blockers)


def preview(db: Session, *, user_id: uuid.UUID, complaint_id: uuid.UUID) -> Preview:
    """What would be sent, to whom, and what blocks it. Read-only."""
    return _inspect(db, user_id=user_id, complaint_id=complaint_id)


def _build_email(
    *,
    submission: Submission,
    complaint: Complaint,
    connection_discom: str,
    ca_number: str,
    manifest: list[dict],
    attachments: tuple[Attachment, ...],
) -> OutgoingEmail:
    title = " ".join((complaint.title or "").split())  # no line breaks in a header
    lines = []
    attach_names = iter(a.filename for a in attachments)
    for item in manifest:
        size_mb = item["size_bytes"] / (1024 * 1024)
        where = f"attached as {next(attach_names)}" if item["attached"] else "not attached"
        lines.append(f"- {item['kind']}, {size_mb:.1f} MB, SHA-256 {item['sha256']} ({where})")
    evidence = "\n".join(lines) or "- none"
    approved = complaint.approved_at.strftime("%Y-%m-%d %H:%M UTC") if complaint.approved_at else ""
    body = f"""JanAwaz complaint reference: {submission.reference}

This complaint was written and approved by the consumer, and is forwarded by JanAwaz, an independent
citizen-assistance platform. JanAwaz is not part of any government body or electricity company.

यह शिकायत उपभोक्ता ने स्वयं तैयार कर स्वीकृत की है और जनआवाज़ (एक स्वतंत्र नागरिक सहायता मंच) के
माध्यम से भेजी गई है। जनआवाज़ किसी सरकारी विभाग या बिजली कंपनी का हिस्सा नहीं है।

DISCOM: {connection_discom}
CA Number: {ca_number}
Category: {complaint.category}
Title: {title}

Complaint:
{complaint.description}

Evidence on file (SHA-256 is shown so the files can be matched later):
{evidence}

Approved by the consumer on: {approved}
Please quote {submission.reference} in any reply.
"""
    settings = get_settings()
    return OutgoingEmail(
        message_id=f"<{submission.id}@janawaz>",
        to=submission.recipient_email,
        subject=f"[JanAwaz {submission.reference}] {title}"[:200],
        text_body=body,
        reply_to=settings.email_reply_to or None,
        attachments=attachments,
    )


def _recent_attempts(db: Session, user_id: uuid.UUID) -> int:
    return db.scalar(
        select(func.count())
        .select_from(AuditEvent)
        .where(
            AuditEvent.actor_user_id == user_id,
            AuditEvent.action == "submission.attempted",
            AuditEvent.created_at >= datetime.now(UTC) - timedelta(hours=1),
        )
    )


# ---------- submit ----------


def submit(
    db: Session,
    sender: EmailSender,
    storage: MediaStorage,
    *,
    user_id: uuid.UUID,
    complaint_id: uuid.UUID,
    idempotency_key: str,
    send_hash: str,
) -> SubmitResult:
    """Send the approved complaint once. Safe to call again with the same key."""
    if not KEY_RE.match(idempotency_key or ""):
        raise InvalidIdempotencyKey("Idempotency-Key must be 8-128 letters, digits or . _ : -")
    complaint = _own_complaint(db, user_id=user_id, complaint_id=complaint_id, lock=True)

    existing = db.scalar(
        select(Submission).where(
            Submission.complaint_id == complaint.id, Submission.idempotency_key == idempotency_key
        )
    )
    if existing is not None:
        if existing.level != 1 or existing.send_hash != send_hash:
            raise IdempotencyKeyReused("This Idempotency-Key was used for a different confirmation")
        return SubmitResult(existing, replayed=True)

    if complaint.status == "submitted":
        raise AlreadySubmitted("This complaint has already been submitted")
    if complaint.status != "approved":
        raise NotApproved("Only an approved complaint can be submitted")

    if _recent_attempts(db, user_id) >= get_settings().submission_max_per_hour:
        raise RateLimited()

    current = _inspect(db, user_id=user_id, complaint_id=complaint_id)
    missing = [
        b
        for b in current.blockers
        if b in ("connection", "category", "title", "description", "evidence")
    ]
    if missing:
        raise NotReady(missing)
    if "approval_outdated" in current.blockers:
        raise ApprovalOutdated("The complaint no longer matches what was approved")
    if "no_verified_recipient" in current.blockers or current.recipient is None:
        raise RecipientUnavailable("No verified recipient is available for this complaint")
    if "submission_in_progress" in current.blockers:
        raise SubmissionInProgress("A submission for this complaint is already in progress")
    if current.send_hash != send_hash:
        raise SendChanged("The recipient or contents changed. Please review them again.")

    review = approval.review(db, user_id=user_id, complaint_id=complaint_id)
    recipient = current.recipient
    submission = Submission(
        complaint_id=complaint.id,
        user_id=user_id,
        idempotency_key=idempotency_key,
        status="pending",
        reference="JA-" + secrets.token_hex(6).upper(),
        approved_hash=complaint.approved_hash,
        send_hash=send_hash,
        recipient_id=recipient.id,
        recipient_name=recipient.name,
        recipient_email=recipient.email,
        recipient_source_url=recipient.official_source_url,
        recipient_verified_on=recipient.verified_on,
        attachment_manifest=current.manifest,
    )
    try:
        db.add(submission)
        db.flush()
        record_audit_event(
            db,
            action="submission.attempted",
            entity_type="submission",
            entity_id=submission.id,
            actor_user_id=user_id,
            metadata={
                "complaint_id": str(complaint.id),
                "reference": submission.reference,
                "recipient_id": recipient.id,
            },
        )
        db.commit()  # the attempt is on record BEFORE anything leaves the system
    except IntegrityError as exc:  # lost a race: someone else's attempt is live
        db.rollback()
        raise SubmissionInProgress(
            "A submission for this complaint is already in progress"
        ) from exc

    attachments = _read_attachments(storage, review.media, current.manifest)
    message = _build_email(
        submission=submission,
        complaint=complaint,
        connection_discom=review.connection.discom,
        ca_number=review.connection.ca_number_normalized,
        manifest=current.manifest,
        attachments=attachments,
    )
    try:
        result = sender.send(message)
    except EmailDeliveryError as exc:
        _mark_failed(db, submission, user_id, exc.code)
        raise SubmissionFailed(submission) from exc
    except Exception as exc:  # never leave a pending row behind for a failure we saw
        _mark_failed(db, submission, user_id, "unexpected_error")
        raise SubmissionFailed(submission) from exc

    submission.status = "sent"
    submission.provider = result.provider
    submission.provider_message_id = result.provider_message_id
    submission.sent_at = datetime.now(UTC)
    complaint.status = "submitted"
    record_audit_event(
        db,
        action="submission.sent",
        entity_type="submission",
        entity_id=submission.id,
        actor_user_id=user_id,
        metadata={"complaint_id": str(complaint.id), "provider": result.provider},
    )
    db.commit()
    return SubmitResult(submission, replayed=False)


def _read_attachments(
    storage: MediaStorage, media: list[MediaAsset], manifest: list[dict]
) -> tuple[Attachment, ...]:
    attach_hashes = {m["sha256"] for m in manifest if m["attached"]}
    out: list[Attachment] = []
    for m in sorted((m for m in media if m.sha256 in attach_hashes), key=lambda m: m.sha256):
        ext = EXTENSIONS.get(m.content_type, "bin")
        out.append(
            Attachment(
                filename=f"document-{len(out) + 1}.{ext}",
                content_type=m.content_type,
                data=b"".join(storage.read(m.storage_key)),
            )
        )
    return tuple(out)


def _mark_failed(db: Session, submission: Submission, user_id: uuid.UUID, code: str) -> None:
    submission.status = "failed"
    submission.error_code = code
    record_audit_event(
        db,
        action="submission.failed",
        entity_type="submission",
        entity_id=submission.id,
        actor_user_id=user_id,
        metadata={"complaint_id": str(submission.complaint_id), "error_code": code},
    )
    db.commit()


# ---------- after sending ----------


def list_submissions(
    db: Session, *, user_id: uuid.UUID, complaint_id: uuid.UUID
) -> list[SubmissionView]:
    """Every attempt for the complaint (oldest first) with its events."""
    _own_complaint(db, user_id=user_id, complaint_id=complaint_id)
    rows = list(
        db.scalars(
            select(Submission)
            .where(Submission.complaint_id == complaint_id)
            .order_by(Submission.created_at, Submission.id)
        )
    )
    views = []
    for row in rows:
        events = list(
            db.scalars(
                select(SubmissionEvent)
                .where(SubmissionEvent.submission_id == row.id)
                .order_by(SubmissionEvent.created_at, SubmissionEvent.id)
            )
        )
        views.append(SubmissionView(row, events))
    return views


def latest_sent(db: Session, complaint_id: uuid.UUID) -> Submission | None:
    """The sent submission at the highest level: the authority the citizen is now waiting on."""
    return db.scalar(
        select(Submission)
        .where(Submission.complaint_id == complaint_id, Submission.status == "sent")
        .order_by(Submission.level.desc())
        .limit(1)
    )


def record_citizen_event(
    db: Session,
    *,
    user_id: uuid.UUID,
    complaint_id: uuid.UUID,
    kind: str,
    official_reference: str | None = None,
    note: str | None = None,
) -> SubmissionEvent:
    """The citizen reports that the authority acknowledged or replied (stored as unverified)."""
    if kind not in CITIZEN_EVENT_KINDS:
        raise SubmissionError("Unsupported event kind")
    _own_complaint(db, user_id=user_id, complaint_id=complaint_id)
    sent = latest_sent(db, complaint_id)
    if sent is None:
        raise NoSentSubmission("Nothing has been sent for this complaint yet")
    event = SubmissionEvent(
        submission_id=sent.id,
        kind=kind,
        source="citizen_reported",
        official_reference=(official_reference or "").strip()[:100] or None,
        note=(note or "").strip()[:MAX_NOTE_CHARS] or None,
        recorded_by_user_id=user_id,
    )
    db.add(event)
    db.flush()
    record_audit_event(
        db,
        action="submission.event_recorded",
        entity_type="submission",
        entity_id=sent.id,
        actor_user_id=user_id,
        metadata={"kind": kind, "source": "citizen_reported"},  # no reference or note text
    )
    db.commit()
    return event


def record_provider_event(
    db: Session, *, submission_id: uuid.UUID, kind: str, note: str | None = None
) -> SubmissionEvent:
    """A delivery fact from the email provider. Called by a verified provider callback.

    There is deliberately no public endpoint for this yet: a provider callback must be
    authenticated (signature check) first. `delivered` is still NOT an acknowledgement.
    """
    if kind not in PROVIDER_EVENT_KINDS:
        raise SubmissionError("Unsupported event kind")
    submission = db.get(Submission, submission_id)
    if submission is None or submission.status != "sent":
        raise NoSentSubmission("No sent submission with this id")
    event = SubmissionEvent(
        submission_id=submission.id, kind=kind, source="provider", note=(note or "")[:200] or None
    )
    db.add(event)
    db.flush()
    record_audit_event(
        db,
        action="submission.event_recorded",
        entity_type="submission",
        entity_id=submission.id,
        metadata={"kind": kind, "source": "provider"},
    )
    db.commit()
    return event
