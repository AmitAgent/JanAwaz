"""Login by one-time code (email or mobile) and bearer-token sessions.

Rules:
- Codes are 6 digits, single use, short-lived, limited to a few attempts, rate limited per contact.
- Contacts and codes are stored only as HMAC hashes; session tokens only as SHA-256 hashes.
- Every failure to verify looks the same, so nobody can learn whether an account exists.
"""

import hashlib
import hmac
import re
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.models import AuthSession, ContactMethod, OtpChallenge, User
from app.services.audit import record_audit_event
from app.services.contacts import normalize_contact
from app.services.otp_sender import OtpDeliveryError, OtpSender

_DEV_SECRET = "dev-only-insecure-secret"
_CODE = re.compile(r"^\d{6}$")


class AuthError(Exception):
    pass


class AuthNotConfigured(AuthError):
    """Login is switched off because the server is not set up safely."""


class TooManyRequests(AuthError):
    def __init__(self, retry_after: int):
        super().__init__("Too many code requests. Try again later.")
        self.retry_after = retry_after


class InvalidCode(AuthError):
    """Wrong, expired, used or locked-out code. Deliberately one message for all of them."""

    def __init__(self) -> None:
        super().__init__("Invalid or expired code")


class CodeDeliveryFailed(AuthError):
    pass


class UnsupportedContact(AuthError):
    """This server cannot deliver a code to that kind of contact."""

    def __init__(self) -> None:
        super().__init__("Codes can only be sent by email right now")


class NotInvited(AuthError):
    """A pilot invite list is set and this contact is not on it."""

    def __init__(self) -> None:
        super().__init__("JanAwaz is open to invited pilot users only")


@dataclass
class LoginResult:
    token: str
    user_id: uuid.UUID
    expires_at: datetime


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def _secret(settings: Settings) -> bytes:
    if settings.app_env != "development" and (
        settings.auth_secret == _DEV_SECRET or len(settings.auth_secret) < 32
    ):
        raise AuthNotConfigured("AUTH_SECRET must be a random value of 32+ characters")
    return settings.auth_secret.encode()


def _hmac(settings: Settings, purpose: str, value: str) -> str:
    return hmac.new(_secret(settings), f"{purpose}:{value}".encode(), hashlib.sha256).hexdigest()


def _contact_hash(settings: Settings, kind: str, value: str) -> str:
    return _hmac(settings, "contact", f"{kind}:{value}")


def _code_hash(settings: Settings, challenge_id: uuid.UUID, code: str) -> str:
    return _hmac(settings, "code", f"{challenge_id}:{code}")


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def request_otp(
    db: Session,
    sender: OtpSender,
    *,
    kind: str,
    value: str,
    now: datetime | None = None,
) -> OtpChallenge:
    """Issue and send a code. Same behavior whether or not the contact has an account.

    Raises InvalidContact, UnsupportedContact, NotInvited, TooManyRequests, AuthNotConfigured,
    CodeDeliveryFailed.
    """
    settings = get_settings()
    now = now or datetime.now(UTC)
    contact = normalize_contact(kind, value)
    # Checked first so that nothing is stored and no cooldown starts for a code we cannot send.
    if kind not in getattr(sender, "kinds", ("email", "mobile")):
        raise UnsupportedContact()
    invited = settings.invited_contacts
    if invited and (kind, contact) not in invited:
        raise NotInvited()
    chash = _contact_hash(settings, kind, contact)

    latest = db.scalar(
        select(OtpChallenge)
        .where(OtpChallenge.contact_hash == chash)
        .order_by(OtpChallenge.created_at.desc())
        .limit(1)
    )
    if latest is not None:
        wait = (
            settings.otp_resend_cooldown_seconds - (now - _aware(latest.created_at)).total_seconds()
        )
        if wait > 0:
            raise TooManyRequests(int(wait) + 1)
    recent = db.scalar(
        select(func.count())
        .select_from(OtpChallenge)
        .where(
            OtpChallenge.contact_hash == chash, OtpChallenge.created_at >= now - timedelta(hours=1)
        )
    )
    if recent >= settings.otp_max_requests_per_hour:
        raise TooManyRequests(3600)

    # A new code replaces any earlier unused one.
    db.execute(
        update(OtpChallenge)
        .where(OtpChallenge.contact_hash == chash, OtpChallenge.consumed_at.is_(None))
        .values(consumed_at=now)
    )
    code = f"{secrets.randbelow(10**6):06d}"
    challenge = OtpChallenge(
        id=uuid.uuid4(),
        kind=kind,
        contact_hash=chash,
        code_hash="",
        expires_at=now + timedelta(seconds=settings.otp_ttl_seconds),
        attempts=0,
        created_at=now,
        updated_at=now,
    )
    challenge.code_hash = _code_hash(settings, challenge.id, code)
    db.add(challenge)
    record_audit_event(
        db,
        action="auth.otp_requested",
        entity_type="otp_challenge",
        entity_id=challenge.id,
        metadata={"kind": kind},
    )
    db.commit()

    try:
        sender.send(kind=kind, contact=contact, code=code)
    except OtpDeliveryError as exc:
        challenge.consumed_at = now
        db.commit()
        raise CodeDeliveryFailed("Could not send the code") from exc
    return challenge


def _find_or_create_user(db: Session, kind: str, contact: str, now: datetime) -> User | None:
    """The user for a verified contact, creating the account on first login."""

    def lookup() -> ContactMethod | None:
        return db.scalar(
            select(ContactMethod).where(ContactMethod.kind == kind, ContactMethod.value == contact)
        )

    method = lookup()
    if method is None:
        try:
            with db.begin_nested():  # a lost race rolls back only this savepoint
                user = User()
                db.add(user)
                db.flush()
                method = ContactMethod(user_id=user.id, kind=kind, value=contact)
                db.add(method)
                db.flush()
        except IntegrityError:
            method = lookup()
            if method is None:
                raise
    if not method.is_verified:
        method.is_verified = True
        method.verified_at = now
    user = db.get(User, method.user_id)
    return user if user is not None and user.is_active else None


def verify_otp(
    db: Session,
    *,
    kind: str,
    value: str,
    code: str,
    now: datetime | None = None,
) -> LoginResult:
    """Check a code and, if right, log the person in (creating their account if new)."""
    settings = get_settings()
    now = now or datetime.now(UTC)
    try:
        contact = normalize_contact(kind, value)
    except ValueError:
        raise InvalidCode() from None
    if not _CODE.match(code):
        raise InvalidCode()
    invited = settings.invited_contacts
    if invited and (kind, contact) not in invited:
        raise InvalidCode()
    chash = _contact_hash(settings, kind, contact)

    challenge = db.scalar(
        select(OtpChallenge)
        .where(OtpChallenge.contact_hash == chash, OtpChallenge.consumed_at.is_(None))
        .order_by(OtpChallenge.created_at.desc())
        .limit(1)
    )
    if challenge is None or _aware(challenge.expires_at) <= now:
        raise InvalidCode()

    # Spend an attempt atomically *before* checking, so parallel guesses cannot beat the limit.
    spent = db.execute(
        update(OtpChallenge)
        .where(
            OtpChallenge.id == challenge.id,
            OtpChallenge.consumed_at.is_(None),
            OtpChallenge.attempts < settings.otp_max_attempts,
        )
        .values(attempts=OtpChallenge.attempts + 1)
    )
    db.commit()
    if spent.rowcount != 1:
        raise InvalidCode()

    if not hmac.compare_digest(challenge.code_hash, _code_hash(settings, challenge.id, code)):
        raise InvalidCode()

    # Single use: only one request can flip consumed_at.
    used = db.execute(
        update(OtpChallenge)
        .where(OtpChallenge.id == challenge.id, OtpChallenge.consumed_at.is_(None))
        .values(consumed_at=now)
    )
    if used.rowcount != 1:
        db.rollback()
        raise InvalidCode()

    user = _find_or_create_user(db, kind, contact, now)
    if user is None:
        db.commit()
        raise InvalidCode()

    token = secrets.token_urlsafe(32)
    expires_at = now + timedelta(days=settings.session_ttl_days)
    session = AuthSession(user_id=user.id, token_hash=_token_hash(token), expires_at=expires_at)
    db.add(session)
    db.flush()
    record_audit_event(
        db,
        action="auth.login",
        entity_type="auth_session",
        entity_id=session.id,
        actor_user_id=user.id,
        metadata={"kind": kind},
    )
    db.commit()
    return LoginResult(token=token, user_id=user.id, expires_at=expires_at)


def authenticate(db: Session, token: str, now: datetime | None = None) -> uuid.UUID | None:
    """The user id for a live session token, or None."""
    now = now or datetime.now(UTC)
    session = db.scalar(select(AuthSession).where(AuthSession.token_hash == _token_hash(token)))
    if session is None or session.revoked_at is not None or _aware(session.expires_at) <= now:
        return None
    user = db.get(User, session.user_id)
    if user is None or not user.is_active:
        return None
    return user.id


def is_invited(db: Session, user_id: uuid.UUID) -> bool:
    """Whether this account may use the service now. Removing a contact ends its access."""
    invited = get_settings().invited_contacts
    if not invited:
        return True
    methods = db.scalars(
        select(ContactMethod).where(
            ContactMethod.user_id == user_id, ContactMethod.is_verified.is_(True)
        )
    )
    return any((m.kind, m.value) in invited for m in methods)


def logout(db: Session, token: str, now: datetime | None = None) -> None:
    """Revoke the session. Safe to call with an unknown or already-revoked token."""
    now = now or datetime.now(UTC)
    session = db.scalar(select(AuthSession).where(AuthSession.token_hash == _token_hash(token)))
    if session is None or session.revoked_at is not None:
        return
    session.revoked_at = now
    record_audit_event(
        db,
        action="auth.logout",
        entity_type="auth_session",
        entity_id=session.id,
        actor_user_id=session.user_id,
    )
    db.commit()
