import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, String, Uuid, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

MEDIA_KINDS = ("video", "audio", "document")


class MediaAsset(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A file a citizen attached to a draft complaint (evidence video, voice note, document).

    The file itself lives in storage under `storage_key`; only metadata is stored here.
    The original filename is deliberately not kept (it can contain personal data).
    `content_type` comes from sniffing the file's bytes, never from the client.
    """

    __tablename__ = "media_assets"
    __table_args__ = (
        CheckConstraint("kind IN ('video', 'audio', 'document')", name="kind_valid"),
        CheckConstraint("size_bytes > 0", name="size_positive"),
        # The same video bytes can be evidence for only one complaint at a time.
        Index(
            "uq_media_assets_video_sha256",
            "sha256",
            unique=True,
            postgresql_where=text("kind = 'video'"),
            sqlite_where=text("kind = 'video'"),
        ),
    )

    complaint_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("complaints.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    content_type: Mapped[str] = mapped_column(String(64), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    # Claimed by the client for videos (when recording finished). Not verifiable server-side.
    client_captured_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
