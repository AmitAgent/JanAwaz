import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.models.audit_event import JSON_TYPE

ESCALATION_STATUSES = ("draft", "approved", "submitted")


class Escalation(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A citizen's request to take a complaint to the NEXT verified authority (Phase 7.3).

    It follows the same path as the first complaint: draft, explicit approval bound to a hash,
    then a previewed, confirmed, idempotent send (a `Submission` with `level` = this level).
    Nothing creates, approves or sends an escalation except the citizen's own request.

    The facts of the message (who did not answer, for how many days, counted from when, which
    verified rule says so, who the next authority is) are computed from the verified rules at
    review time and covered by `approved_hash`. `approved_facts` keeps a copy of exactly what
    the citizen approved, so a later change to the rules file cannot rewrite history.
    `note` is the citizen's own optional text, editable only while a draft.

    One escalation per complaint per level (database rule).
    """

    __tablename__ = "escalations"
    __table_args__ = (
        CheckConstraint("status IN ('draft', 'approved', 'submitted')", name="status_valid"),
        CheckConstraint("level >= 2 AND level <= 5", name="level_valid"),
        # Anything past draft must carry proof of the citizen's approval and what they approved.
        CheckConstraint(
            "status = 'draft' OR (approved_at IS NOT NULL AND approved_hash IS NOT NULL "
            "AND approved_facts IS NOT NULL)",
            name="nondraft_has_proof",
        ),
        UniqueConstraint("complaint_id", "level", name="uq_escalations_complaint_level"),
    )

    complaint_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("complaints.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    level: Mapped[int] = mapped_column(Integer, nullable=False)
    # The sent submission one level down: the one whose response time ran out.
    from_submission_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("submissions.id", ondelete="RESTRICT"), nullable=False
    )
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="draft", nullable=False)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    approved_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    approved_facts: Mapped[dict[str, Any] | None] = mapped_column(JSON_TYPE, nullable=True)
