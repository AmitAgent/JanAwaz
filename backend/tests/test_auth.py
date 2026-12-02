from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app.core.config import Settings
from app.models import AuditEvent, AuthSession, ContactMethod, OtpChallenge, User
from app.services import auth as svc
from app.services.otp_sender import OtpDeliveryError

T0 = datetime(2026, 12, 2, 10, 0, tzinfo=UTC)


class Capture:
    def __init__(self):
        self.sent = []

    def send(self, *, kind, contact, code):
        self.sent.append((kind, contact, code))

    @property
    def code(self):
        return self.sent[-1][2]


class Broken:
    def send(self, **_):
        raise OtpDeliveryError("down")


@pytest.fixture
def settings(monkeypatch):
    s = Settings(auth_secret="x" * 40)
    monkeypatch.setattr(svc, "get_settings", lambda: s)
    return s


def _login(db, sender, now=T0, value="9876543210"):
    svc.request_otp(db, sender, kind="mobile", value=value, now=now)
    return svc.verify_otp(db, kind="mobile", value=value, code=sender.code, now=now)


def test_login_creates_user_and_verified_contact(db, settings):
    sender = Capture()
    result = _login(db, sender)
    assert sender.sent[0][:2] == ("mobile", "+919876543210")
    method = db.scalar(select(ContactMethod))
    assert (
        method.value == "+919876543210" and method.is_verified and method.user_id == result.user_id
    )
    assert svc.authenticate(db, result.token, now=T0) == result.user_id


def test_second_login_reuses_the_same_user(db, settings):
    sender = Capture()
    first = _login(db, sender, now=T0)
    second = _login(db, sender, now=T0 + timedelta(minutes=5), value="+91 98765 43210")
    assert first.user_id == second.user_id
    assert db.query(User).count() == 1


def test_code_is_single_use(db, settings):
    sender = Capture()
    svc.request_otp(db, sender, kind="mobile", value="9876543210", now=T0)
    svc.verify_otp(db, kind="mobile", value="9876543210", code=sender.code, now=T0)
    with pytest.raises(svc.InvalidCode):
        svc.verify_otp(db, kind="mobile", value="9876543210", code=sender.code, now=T0)


def test_wrong_code_rejected_and_locks_out_after_max_attempts(db, settings):
    sender = Capture()
    svc.request_otp(db, sender, kind="mobile", value="9876543210", now=T0)
    real = sender.code
    wrong = "000000" if real != "000000" else "111111"
    for _ in range(settings.otp_max_attempts):
        with pytest.raises(svc.InvalidCode):
            svc.verify_otp(db, kind="mobile", value="9876543210", code=wrong, now=T0)
    # Even the right code no longer works: the challenge is locked.
    with pytest.raises(svc.InvalidCode):
        svc.verify_otp(db, kind="mobile", value="9876543210", code=real, now=T0)
    assert db.query(AuthSession).count() == 0


def test_expired_code_rejected(db, settings):
    sender = Capture()
    svc.request_otp(db, sender, kind="email", value="a@b.com", now=T0)
    later = T0 + timedelta(seconds=settings.otp_ttl_seconds + 1)
    with pytest.raises(svc.InvalidCode):
        svc.verify_otp(db, kind="email", value="a@b.com", code=sender.code, now=later)


def test_unknown_contact_and_bad_input_look_the_same_as_a_wrong_code(db, settings):
    for kind, value, code in [
        ("mobile", "9123456789", "123456"),  # never requested
        ("mobile", "garbage", "123456"),
        ("email", "a@b.com", "12ab56"),
    ]:
        with pytest.raises(svc.InvalidCode) as exc:
            svc.verify_otp(db, kind=kind, value=value, code=code, now=T0)
        assert str(exc.value) == "Invalid or expired code"


def test_new_request_replaces_the_old_code(db, settings):
    sender = Capture()
    svc.request_otp(db, sender, kind="mobile", value="9876543210", now=T0)
    old = sender.code
    t1 = T0 + timedelta(seconds=settings.otp_resend_cooldown_seconds + 1)
    svc.request_otp(db, sender, kind="mobile", value="9876543210", now=t1)
    if old != sender.code:
        with pytest.raises(svc.InvalidCode):
            svc.verify_otp(db, kind="mobile", value="9876543210", code=old, now=t1)
    svc.verify_otp(db, kind="mobile", value="9876543210", code=sender.code, now=t1)


def test_resend_cooldown(db, settings):
    sender = Capture()
    svc.request_otp(db, sender, kind="mobile", value="9876543210", now=T0)
    with pytest.raises(svc.TooManyRequests) as exc:
        svc.request_otp(
            db, sender, kind="mobile", value="9876543210", now=T0 + timedelta(seconds=10)
        )
    assert 0 < exc.value.retry_after <= settings.otp_resend_cooldown_seconds + 1


def test_hourly_cap(db, settings):
    sender = Capture()
    step = timedelta(seconds=settings.otp_resend_cooldown_seconds + 1)
    for i in range(settings.otp_max_requests_per_hour):
        svc.request_otp(db, sender, kind="mobile", value="9876543210", now=T0 + step * i)
    with pytest.raises(svc.TooManyRequests):
        svc.request_otp(
            db,
            sender,
            kind="mobile",
            value="9876543210",
            now=T0 + step * settings.otp_max_requests_per_hour,
        )
    # Another number is unaffected.
    svc.request_otp(db, sender, kind="mobile", value="9876543211", now=T0)


def test_nothing_sensitive_is_stored(db, settings):
    sender = Capture()
    svc.request_otp(db, sender, kind="mobile", value="9876543210", now=T0)
    svc.verify_otp(db, kind="mobile", value="9876543210", code=sender.code, now=T0)
    challenge = db.scalar(select(OtpChallenge))
    for stored in (challenge.contact_hash, challenge.code_hash):
        assert len(stored) == 64
        assert "9876543210" not in stored and sender.code not in stored
    for event in db.scalars(select(AuditEvent)):
        blob = f"{event.action}{event.event_metadata}"
        assert "9876543210" not in blob and sender.code not in blob


def test_tokens_are_stored_hashed_and_expire(db, settings):
    result = _login(db, Capture())
    stored = db.scalar(select(AuthSession))
    assert stored.token_hash != result.token and result.token not in stored.token_hash
    assert svc.authenticate(db, result.token, now=T0 + timedelta(days=6)) == result.user_id
    assert svc.authenticate(db, result.token, now=T0 + timedelta(days=8)) is None
    assert svc.authenticate(db, "not-a-token", now=T0) is None


def test_logout_revokes_and_is_repeatable(db, settings):
    result = _login(db, Capture())
    svc.logout(db, result.token, now=T0)
    assert svc.authenticate(db, result.token, now=T0) is None
    svc.logout(db, result.token, now=T0)  # no error
    svc.logout(db, "unknown", now=T0)  # no error
    actions = [e.action for e in db.scalars(select(AuditEvent))]
    assert actions.count("auth.logout") == 1 and "auth.login" in actions


def test_inactive_user_cannot_log_in_or_use_old_token(db, settings):
    sender = Capture()
    result = _login(db, sender)
    db.get(User, result.user_id).is_active = False
    db.commit()
    assert svc.authenticate(db, result.token, now=T0) is None
    t1 = T0 + timedelta(minutes=5)
    svc.request_otp(db, sender, kind="mobile", value="9876543210", now=t1)
    with pytest.raises(svc.InvalidCode):
        svc.verify_otp(db, kind="mobile", value="9876543210", code=sender.code, now=t1)


def test_delivery_failure_voids_the_code(db, settings):
    with pytest.raises(svc.CodeDeliveryFailed):
        svc.request_otp(db, Broken(), kind="mobile", value="9876543210", now=T0)
    assert db.scalar(select(OtpChallenge)).consumed_at is not None


def test_refuses_weak_secret_outside_development(db, monkeypatch):
    weak = Settings(app_env="production", auth_secret="dev-only-insecure-secret")
    monkeypatch.setattr(svc, "get_settings", lambda: weak)
    with pytest.raises(svc.AuthNotConfigured):
        svc.request_otp(db, Capture(), kind="mobile", value="9876543210", now=T0)
    short = Settings(app_env="production", auth_secret="short")
    monkeypatch.setattr(svc, "get_settings", lambda: short)
    with pytest.raises(svc.AuthNotConfigured):
        svc.request_otp(db, Capture(), kind="mobile", value="9876543210", now=T0)
