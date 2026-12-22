"""Login codes by email."""

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.api import deps
from app.api.deps import get_otp_sender
from app.core.config import Settings
from app.core.security import production_problems
from app.db.session import get_db
from app.main import app
from app.services.email_sender import ConsoleEmailSender, EmailDeliveryError
from app.services.otp_sender import EmailOtpSender, OtpDeliveryError


@pytest.fixture
def mail():
    return ConsoleEmailSender()


@pytest.fixture
def client(db, mail):
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_otp_sender] = lambda: EmailOtpSender(mail, ttl_seconds=600)
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


def test_code_arrives_by_email_and_logs_in(client, mail):
    body = {"kind": "email", "value": "a@example.com"}
    assert client.post("/auth/otp/request", json=body).status_code == 202
    (message,) = mail.outbox
    code = message.text_body.split("code is ")[1][:6]
    assert message.to == "a@example.com"
    assert code not in message.subject
    assert client.post("/auth/otp/verify", json={**body, "code": code}).status_code == 200


def test_mobile_is_refused_without_starting_a_cooldown(client, mail):
    body = {"kind": "mobile", "value": "9800000000"}
    for _ in range(2):
        assert client.post("/auth/otp/request", json=body).status_code == 400
    assert mail.outbox == []


def test_a_mail_failure_is_a_delivery_error():
    class Broken:
        def send(self, message):
            raise EmailDeliveryError("smtp_error")

    with pytest.raises(OtpDeliveryError):
        EmailOtpSender(Broken(), ttl_seconds=600).send(
            kind="email", contact="a@example.com", code="123456"
        )


def test_email_login_needs_smtp_settings(monkeypatch):
    s = Settings(_env_file=None, app_env="production", otp_sender="email", smtp_host="")
    assert any("OTP_SENDER=email" in p for p in production_problems(s))
    monkeypatch.setattr(deps, "get_settings", lambda: s)
    with pytest.raises(HTTPException):
        deps.get_otp_sender()
    s = Settings(_env_file=None, otp_sender="email", smtp_host="mail", email_from="a@b.co")
    monkeypatch.setattr(deps, "get_settings", lambda: s)
    assert isinstance(deps.get_otp_sender(), EmailOtpSender)
