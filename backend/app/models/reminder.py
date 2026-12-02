import uuid
from datetime import date, datetime

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

EMAIL_STATUSES = ("pending", "sent", "failed", "skipped")


class Reminder(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A notice to the CITIZEN that an authority's verified response time has passed (Phase 7).

    A reminder is only a notice. It is never sent to an authority and it starts no escalation.
    It records the rule it was based on (copied, so a later change to the rules file cannot
    rewrite history), so the citizen can always see why they were reminded.

    The row is written and committed BEFORE the email is tried, and there is one reminder per
    complaint per level (database rule), so a crash or a second job run can never remind twice.
    `email_status` is only about the optional email copy; the row itself is the in-app notice.
    """

    __tablename__ = "reminders"
    __table_args__ = (
        CheckConstraint(
            "email_status IN ('pending', 'sent', 'failed', 'skipped')", name="email_status_valid"
        ),
        CheckConstraint("level >= 1", name="level_valid"),
        UniqueConstraint("complaint_id", "level", name="uq_reminders_complaint_level"),
    )

    complaint_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("complaints.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    submission_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("submissions.id", ondelete="RESTRICT"), nullable=False
    )
    level: Mapped[int] = mapped_column(Integer, nullable=False)
    rule_id: Mapped[str] = mapped_column(String(64), nullable=False)
    authority_name: Mapped[str] = mapped_column(String(200), nullable=False)
    response_days: Mapped[int] = mapped_column(Integer, nullable=False)
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    rule_source_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    rule_verified_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    email_status: Mapped[str] = mapped_column(String(16), default="pending", nullable=False)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    provider_message_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
