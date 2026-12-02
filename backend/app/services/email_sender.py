"""Sending email (Phase 6). Same adapter idea as the OTP, AI and speech adapters.

"Sent" here means the provider accepted the message. It is not proof that the authority received
or registered the complaint.
"""

import logging
import smtplib
import uuid
from dataclasses import dataclass, field
from email.message import EmailMessage
from typing import Protocol

logger = logging.getLogger("janawaz.email")


class EmailDeliveryError(Exception):
    """The provider did not accept the message. Carries a short code, never provider details."""

    def __init__(self, code: str = "provider_error"):
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class Attachment:
    filename: str
    content_type: str
    data: bytes


@dataclass(frozen=True)
class OutgoingEmail:
    message_id: str  # we choose it, so the provider-side trace matches our submission row
    to: str
    subject: str
    text_body: str
    reply_to: str | None = None
    attachments: tuple[Attachment, ...] = ()


@dataclass(frozen=True)
class SendResult:
    provider: str
    provider_message_id: str


class EmailSender(Protocol):
    def send(self, message: OutgoingEmail) -> SendResult: ...


@dataclass
class ConsoleEmailSender:
    """Development only: keeps the message in memory and logs its header. Nothing is sent."""

    outbox: list[OutgoingEmail] = field(default_factory=list)

    def send(self, message: OutgoingEmail) -> SendResult:
        self.outbox.append(message)
        logger.warning("DEV EMAIL to %s: %s", message.to, message.subject)
        return SendResult(provider="console", provider_message_id=f"console-{uuid.uuid4()}")


class SmtpEmailSender:
    """Any SMTP server (a managed transactional provider's SMTP relay works).

    Tested against a mocked SMTP only, never a live server (see docs/BUILD_STATUS.md).
    """

    def __init__(
        self,
        *,
        host: str,
        port: int,
        from_address: str,
        username: str = "",
        password: str = "",
        starttls: bool = True,
        timeout: float = 30.0,
    ) -> None:
        self.host = host
        self.port = port
        self.from_address = from_address
        self.username = username
        self.password = password
        self.starttls = starttls
        self.timeout = timeout

    def _build(self, message: OutgoingEmail) -> EmailMessage:
        msg = EmailMessage()
        msg["From"] = self.from_address
        msg["To"] = message.to
        msg["Subject"] = message.subject
        msg["Message-ID"] = message.message_id
        if message.reply_to:
            msg["Reply-To"] = message.reply_to
        msg.set_content(message.text_body)
        for att in message.attachments:
            maintype, _, subtype = att.content_type.partition("/")
            msg.add_attachment(
                att.data,
                maintype=maintype,
                subtype=subtype or "octet-stream",
                filename=att.filename,
            )
        return msg

    def send(self, message: OutgoingEmail) -> SendResult:
        msg = self._build(message)
        try:
            with smtplib.SMTP(self.host, self.port, timeout=self.timeout) as smtp:
                if self.starttls:
                    smtp.starttls()
                if self.username:
                    smtp.login(self.username, self.password)
                smtp.send_message(msg)
        except (smtplib.SMTPException, OSError) as exc:
            logger.error("SMTP send failed: %s", type(exc).__name__)
            raise EmailDeliveryError("smtp_error") from exc
        return SendResult(provider="smtp", provider_message_id=message.message_id)
