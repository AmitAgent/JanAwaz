from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class OtpChallenge(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One login code sent to an email or mobile number.

    The contact and the code are stored only as keyed hashes (HMAC), so the table holds no
    phone numbers, emails or usable codes. A challenge dies when it is used, replaced by a
    newer one, expired, or out of attempts.
    """

    __tablename__ = "otp_challenges"
    __table_args__ = (CheckConstraint("kind IN ('email', 'mobile')", name="kind_valid"),)

    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    contact_hash: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    code_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
