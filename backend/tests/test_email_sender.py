import smtplib

import pytest

from app.services import email_sender as es
from app.services.email_sender import (
    Attachment,
    ConsoleEmailSender,
    EmailDeliveryError,
    OutgoingEmail,
    SmtpEmailSender,
)

MSG = OutgoingEmail(
    message_id="<abc@janawaz>",
    to="office@example.org",
    subject="[JanAwaz JA-1] No power",
    text_body="Hello",
    reply_to="replies@janawaz.test",
    attachments=(Attachment("document-1.pdf", "application/pdf", b"%PDF-1.7 data"),),
)


class FakeSMTP:
    instances: list["FakeSMTP"] = []
    fail_on: str | None = None

    def __init__(self, host, port, timeout=None):
        self.args = (host, port, timeout)
        self.calls: list[str] = []
        self.sent = None
        FakeSMTP.instances.append(self)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def starttls(self):
        self.calls.append("starttls")

    def login(self, user, password):
        if FakeSMTP.fail_on == "login":
            raise smtplib.SMTPAuthenticationError(535, b"bad credentials hunter2")
        self.calls.append(f"login:{user}")

    def send_message(self, msg):
        if FakeSMTP.fail_on == "send":
            raise ConnectionRefusedError("refused")
        self.calls.append("send")
        self.sent = msg


@pytest.fixture(autouse=True)
def fake_smtp(monkeypatch):
    FakeSMTP.instances = []
    FakeSMTP.fail_on = None
    monkeypatch.setattr(es.smtplib, "SMTP", FakeSMTP)


def _sender(**kw):
    return SmtpEmailSender(
        host="smtp.example.org",
        port=587,
        from_address="complaints@janawaz.test",
        username="user",
        password="hunter2",
        **kw,
    )


def test_console_sender_keeps_the_message_and_sends_nothing():
    sender = ConsoleEmailSender()
    result = sender.send(MSG)
    assert result.provider == "console" and result.provider_message_id.startswith("console-")
    assert sender.outbox == [MSG]
    assert not FakeSMTP.instances


def test_smtp_sends_with_tls_login_headers_and_attachment():
    result = _sender().send(MSG)

    (smtp,) = FakeSMTP.instances
    assert smtp.calls == ["starttls", "login:user", "send"]
    assert result.provider == "smtp" and result.provider_message_id == "<abc@janawaz>"
    sent = smtp.sent
    assert sent["From"] == "complaints@janawaz.test" and sent["To"] == "office@example.org"
    assert sent["Reply-To"] == "replies@janawaz.test" and sent["Message-ID"] == "<abc@janawaz>"
    (attachment,) = list(sent.iter_attachments())
    assert attachment.get_filename() == "document-1.pdf"
    assert attachment.get_content_type() == "application/pdf"


def test_smtp_without_login_or_tls_when_not_configured():
    s = SmtpEmailSender(host="h", port=25, from_address="a@b.org", starttls=False)
    s.send(MSG)
    assert FakeSMTP.instances[0].calls == ["send"]


@pytest.mark.parametrize("where", ["login", "send"])
def test_smtp_failures_become_a_short_code_without_details(where):
    FakeSMTP.fail_on = where
    with pytest.raises(EmailDeliveryError) as err:
        _sender().send(MSG)
    assert err.value.code == "smtp_error"
    assert "hunter2" not in str(err.value) and "refused" not in str(err.value)
