import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class Complaint(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A citizen complaint: a `draft` the citizen can edit, `approved` (locked), or `submitted`.

    `connection_id` is optional: a draft may exist before the citizen picks a connection.
    The service layer only allows a connection the complaint's user has linked.

    `approved` means the citizen explicitly approved this exact content. `approved_at` and
    `approved_hash` record when, and the hash of what they reviewed. Only the citizen's own
    request can set them (see app/services/approval.py); nothing automated does.

    `submitted` means an approved complaint was handed to the email provider (see
    app/services/submission.py). It stays locked and cannot be reopened. It does not mean the
    authority acknowledged it.
    """

    __tablename__ = "complaints"
    __table_args__ = (
        CheckConstraint("status IN ('draft', 'approved', 'submitted')", name="status_valid"),
        # Anything past draft must carry proof of the citizen's approval.
        CheckConstraint(
            "status = 'draft' OR (approved_at IS NOT NULL AND approved_hash IS NOT NULL)",
            name="nondraft_has_proof",
        ),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    connection_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("connections.id", ondelete="RESTRICT"), index=True, nullable=True
    )
    status: Mapped[str] = mapped_column(String(32), default="draft", nullable=False)
    category: Mapped[str | None] = mapped_column(String(64), nullable=True)
    title: Mapped[str | None] = mapped_column(String(200), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    approved_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)

    user: Mapped["User"] = relationship(back_populates="complaints")  # noqa: F821
