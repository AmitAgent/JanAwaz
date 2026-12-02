import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin, utcnow
from app.models.audit_event import JSON_TYPE

SUBMISSION_STATUSES = ("pending", "sent", "failed")
EVENT_KINDS = ("delivered", "bounced", "official_acknowledged", "official_reply")
EVENT_SOURCES = ("provider", "citizen_reported", "reviewer")


class Submission(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One attempt to send an approved complaint to an official recipient.

    One row per attempt per level: level 1 is the first complaint, a higher level is an escalation.

    `sent` means the email provider accepted the message. It does NOT mean the authority received,
    registered or accepted the complaint: that is only ever shown by a `SubmissionEvent`.

    The row is written as `pending` and committed BEFORE anything is sent, so a crash can never
    lead to a silent duplicate. It records exactly what was approved and sent: the content hash,
    the recipient (copied, so a later config change cannot rewrite history) and the attachment
    manifest.
    """

    __tablename__ = "submissions"
    __table_args__ = (
        CheckConstraint("status IN ('pending', 'sent', 'failed')", name="status_valid"),
        CheckConstraint("status != 'sent' OR sent_at IS NOT NULL", name="sent_has_time"),
        CheckConstraint("level >= 1", name="level_valid"),
        # Level 1 is the first complaint; any higher level exists only for an escalation.
        CheckConstraint(
            "(level = 1 AND escalation_id IS NULL) OR (level > 1 AND escalation_id IS NOT NULL)",
            name="escalation_matches_level",
        ),
        UniqueConstraint("complaint_id", "idempotency_key", name="uq_submissions_complaint_key"),
        # At most one live submission per complaint and level: a failed attempt may be retried,
        # a pending or sent one may not be duplicated.
        Index(
            "uq_submissions_one_live",
            "complaint_id",
            "level",
            unique=True,
            postgresql_where=text("status IN ('pending', 'sent')"),
            sqlite_where=text("status IN ('pending', 'sent')"),
        ),
    )

    complaint_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("complaints.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    # 1 = the first complaint; 2 and up = an escalation (then `escalation_id` is set).
    level: Mapped[int] = mapped_column(Integer, default=1, server_default="1", nullable=False)
    escalation_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("escalations.id", ondelete="RESTRICT"), nullable=True
    )
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="pending", nullable=False)
    # Case-specific reference placed in the subject and body so replies can be matched.
    reference: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    approved_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    send_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    recipient_id: Mapped[str] = mapped_column(String(64), nullable=False)
    recipient_name: Mapped[str] = mapped_column(String(200), nullable=False)
    recipient_email: Mapped[str] = mapped_column(String(320), nullable=False)
    recipient_source_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    recipient_verified_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    attachment_manifest: Mapped[list[dict[str, Any]]] = mapped_column(JSON_TYPE, nullable=False)
    provider: Mapped[str | None] = mapped_column(String(32), nullable=True)
    provider_message_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class SubmissionEvent(UUIDPrimaryKeyMixin, Base):
    """Append-only fact about a submission after it was sent.

    `delivered` / `bounced` come from the email provider. `official_acknowledged` and
    `official_reply` say the authority responded; today only the citizen can report them
    (`citizen_reported`), and that is shown as such, never as verified.
    """

    __tablename__ = "submission_events"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('delivered', 'bounced', 'official_acknowledged', 'official_reply')",
            name="kind_valid",
        ),
        CheckConstraint(
            "source IN ('provider', 'citizen_reported', 'reviewer')", name="source_valid"
        ),
    )

    submission_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("submissions.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    source: Mapped[str] = mapped_column(String(32), nullable=False)
    official_reference: Mapped[str | None] = mapped_column(String(100), nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    recorded_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
