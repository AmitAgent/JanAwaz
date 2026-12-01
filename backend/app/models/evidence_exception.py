import uuid

from sqlalchemy import CheckConstraint, ForeignKey, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

EXCEPTION_STATUSES = ("pending_review", "approved", "rejected")


class EvidenceException(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """The 'assisted alternative': a citizen who cannot record a fresh video asks for human review.

    One per complaint. Only the request is built in Phase 3; reviewer actions come later.
    """

    __tablename__ = "evidence_exceptions"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending_review', 'approved', 'rejected')", name="status_valid"
        ),
    )

    complaint_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("complaints.id", ondelete="RESTRICT"),
        unique=True,
        nullable=False,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="pending_review", nullable=False)
