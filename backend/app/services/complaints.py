import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import Complaint
from app.services.audit import record_audit_event
from app.services.connections import require_linked


class TooManyDrafts(Exception):
    """The person already holds the maximum number of unsubmitted drafts."""


def create_draft_complaint(
    db: Session,
    *,
    user_id: uuid.UUID,
    connection_id: uuid.UUID | None = None,
    category: str | None = None,
    title: str | None = None,
    description: str | None = None,
) -> Complaint:
    """Create a draft complaint and its audit event in one transaction.

    If `connection_id` is given, the user must have linked that connection
    (raises ConnectionAccessDenied otherwise).
    """
    if connection_id is not None:
        require_linked(db, user_id=user_id, connection_id=connection_id)
    open_drafts = db.scalar(
        select(func.count())
        .select_from(Complaint)
        .where(Complaint.user_id == user_id, Complaint.status == "draft")
    )
    if open_drafts >= get_settings().max_drafts_per_user:
        raise TooManyDrafts("Too many unfinished drafts. Finish or remove one first")
    complaint = Complaint(
        user_id=user_id,
        connection_id=connection_id,
        status="draft",
        category=category,
        title=title,
        description=description,
    )
    db.add(complaint)
    db.flush()  # assigns complaint.id
    record_audit_event(
        db,
        action="complaint.draft_created",
        entity_type="complaint",
        entity_id=complaint.id,
        actor_user_id=user_id,
    )
    db.commit()
    return complaint


def list_complaints(db: Session, *, user_id: uuid.UUID) -> list[Complaint]:
    """All of a user's own complaints, newest first."""
    return list(
        db.scalars(
            select(Complaint)
            .where(Complaint.user_id == user_id)
            .order_by(Complaint.created_at.desc())
        )
    )


def get_own_complaint(
    db: Session, *, user_id: uuid.UUID, complaint_id: uuid.UUID
) -> Complaint | None:
    """The complaint if it is the user's own, else None (same answer for missing or not yours)."""
    return db.scalar(
        select(Complaint).where(Complaint.id == complaint_id, Complaint.user_id == user_id)
    )


class DraftUpdateError(Exception):
    pass


class ComplaintNotEditable(DraftUpdateError):
    """Only drafts can be edited."""


class UnknownCategory(DraftUpdateError):
    pass


EDITABLE_FIELDS = ("category", "title", "description")


def update_draft_complaint(
    db: Session, *, user_id: uuid.UUID, complaint_id: uuid.UUID, changes: dict[str, str | None]
) -> Complaint | None:
    """Apply the citizen's own edits to their draft. Returns None if it is not their complaint.

    This is also how an AI suggestion is accepted: the citizen sends the (possibly edited)
    text themselves. The AI never writes to a complaint.
    """
    from app.services.complaint_categories import CATEGORIES

    complaint = get_own_complaint(db, user_id=user_id, complaint_id=complaint_id)
    if complaint is None:
        return None
    if complaint.status != "draft":
        raise ComplaintNotEditable("Only draft complaints can be edited")
    if changes.get("category") is not None and changes["category"] not in CATEGORIES:
        raise UnknownCategory("Unknown category")
    changed = [f for f in EDITABLE_FIELDS if f in changes]
    for field in changed:
        setattr(complaint, field, changes[field])
    if changed:
        record_audit_event(
            db,
            action="complaint.draft_updated",
            entity_type="complaint",
            entity_id=complaint.id,
            actor_user_id=user_id,
            metadata={"fields": changed},
        )
    db.commit()
    return complaint
