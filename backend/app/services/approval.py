"""Citizen approval of a complaint (Phase 5).

The rule: a complaint is never submitted without the citizen's explicit approval. Here that is
code, not convention:

- `review()` shows the citizen exactly what would be sent, plus a `review_hash` over that content.
- `approve()` only works if the citizen sends back that same hash and confirms. If anything changed
  since they looked (text, connection, evidence), the hash no longer matches and nothing is
  approved.
- Approved complaints are locked: edits, uploads and deletes already require `status == 'draft'`.
- `reopen()` returns an approved complaint to draft so the citizen can change it. Approval has to
  be given again afterwards.

Nothing automated calls `approve()`. AI output only ever reaches a complaint through the citizen's
own `PATCH`, and the AI endpoints never touch status.
"""

import hashlib
import json
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Complaint, Connection, EvidenceException, MediaAsset
from app.services.audit import record_audit_event
from app.services.complaint_categories import CATEGORIES
from app.services.media import evidence_summary

MIN_TITLE_CHARS = 5
MIN_DESCRIPTION_CHARS = 20
HASH_VERSION = 1


class ApprovalError(Exception):
    """Base class for approval problems the API maps to HTTP errors."""


class ComplaintNotFound(ApprovalError):
    """No such complaint for this user (also used for other users' complaints: no leaking)."""


class NotADraft(ApprovalError):
    """Only a draft can be approved."""


class NotApproved(ApprovalError):
    """Only an approved complaint can be reopened."""


class NotReady(ApprovalError):
    """Something required is missing. `missing` lists machine-readable reasons."""

    def __init__(self, missing: list[str]):
        super().__init__("The complaint is not ready for approval")
        self.missing = missing


class ReviewChanged(ApprovalError):
    """The complaint changed after the citizen reviewed it."""


@dataclass
class Review:
    complaint: Complaint
    connection: Connection | None
    media: list[MediaAsset]
    evidence: dict
    missing: list[str]
    review_hash: str

    @property
    def ready(self) -> bool:
        return not self.missing


def _own_complaint(
    db: Session, *, user_id: uuid.UUID, complaint_id: uuid.UUID, lock: bool = False
) -> Complaint:
    stmt = select(Complaint).where(Complaint.id == complaint_id, Complaint.user_id == user_id)
    if lock:
        stmt = stmt.with_for_update()  # serializes with concurrent edits on PostgreSQL
    complaint = db.scalar(stmt)
    if complaint is None:
        raise ComplaintNotFound("Complaint not found")
    return complaint


def _media(db: Session, complaint_id: uuid.UUID) -> list[MediaAsset]:
    return list(
        db.scalars(
            select(MediaAsset)
            .where(MediaAsset.complaint_id == complaint_id)
            .order_by(MediaAsset.created_at, MediaAsset.id)
        )
    )


def _missing(complaint: Complaint, evidence: dict) -> list[str]:
    missing: list[str] = []
    if complaint.connection_id is None:
        missing.append("connection")
    if complaint.category not in CATEGORIES:
        missing.append("category")
    if len((complaint.title or "").strip()) < MIN_TITLE_CHARS:
        missing.append("title")
    if len((complaint.description or "").strip()) < MIN_DESCRIPTION_CHARS:
        missing.append("description")
    if not evidence["evidence_requirement_met"]:
        missing.append("evidence")
    return missing


def content_hash(
    complaint: Complaint, media: list[MediaAsset], exception: EvidenceException | None
) -> str:
    """A fingerprint of everything the citizen approves.

    Covers the text, the connection, each attached file (by content hash) and the
    assisted-alternative reason. It does not cover the review status of the assisted alternative:
    a reviewer's decision is a condition for approval, not part of what the citizen wrote.
    """
    payload = {
        "v": HASH_VERSION,
        "complaint_id": str(complaint.id),
        "connection_id": str(complaint.connection_id) if complaint.connection_id else None,
        "category": complaint.category,
        "title": complaint.title,
        "description": complaint.description,
        "media": sorted((m.kind, m.sha256) for m in media),
        "exception_reason": exception.reason if exception else None,
    }
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _build_review(db: Session, complaint: Complaint) -> Review:
    media = _media(db, complaint.id)
    exception = db.scalar(
        select(EvidenceException).where(EvidenceException.complaint_id == complaint.id)
    )
    connection = db.get(Connection, complaint.connection_id) if complaint.connection_id else None
    evidence = evidence_summary(db, user_id=complaint.user_id, complaint_id=complaint.id)
    return Review(
        complaint=complaint,
        connection=connection,
        media=media,
        evidence=evidence,
        missing=_missing(complaint, evidence),
        review_hash=content_hash(complaint, media, exception),
    )


def review(db: Session, *, user_id: uuid.UUID, complaint_id: uuid.UUID) -> Review:
    """What the citizen reviews before approving. Read-only; works for drafts and approved ones."""
    complaint = _own_complaint(db, user_id=user_id, complaint_id=complaint_id)
    return _build_review(db, complaint)


def approve(
    db: Session, *, user_id: uuid.UUID, complaint_id: uuid.UUID, review_hash: str
) -> Complaint:
    """Record the citizen's explicit approval of exactly the content they reviewed."""
    complaint = _own_complaint(db, user_id=user_id, complaint_id=complaint_id, lock=True)
    if complaint.status != "draft":
        raise NotADraft("Only a draft complaint can be approved")
    current = _build_review(db, complaint)
    if current.missing:
        raise NotReady(current.missing)
    if review_hash != current.review_hash:
        raise ReviewChanged("The complaint changed after you reviewed it. Please review it again.")
    complaint.status = "approved"
    complaint.approved_at = datetime.now(UTC)
    complaint.approved_hash = current.review_hash
    record_audit_event(
        db,
        action="complaint.approved",
        entity_type="complaint",
        entity_id=complaint.id,
        actor_user_id=user_id,
        metadata={"review_hash": current.review_hash},  # a hash only, never the text
    )
    db.commit()
    return complaint


def reopen(db: Session, *, user_id: uuid.UUID, complaint_id: uuid.UUID) -> Complaint:
    """Take an approved complaint back to draft to change it. Approval must be given again."""
    complaint = _own_complaint(db, user_id=user_id, complaint_id=complaint_id, lock=True)
    if complaint.status != "approved":
        raise NotApproved("Only an approved complaint can be reopened")
    complaint.status = "draft"
    complaint.approved_at = None
    complaint.approved_hash = None
    record_audit_event(
        db,
        action="complaint.reopened",
        entity_type="complaint",
        entity_id=complaint.id,
        actor_user_id=user_id,
    )
    db.commit()
    return complaint
