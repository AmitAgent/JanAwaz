import logging
import uuid
from typing import Protocol

from app.services.email_sender import EmailDeliveryError, EmailSender, OutgoingEmail

logger = logging.getLogger("janawaz.otp")


class OtpDeliveryError(Exception):
    """The code could not be delivered."""


class OtpSender(Protocol):
    def send(self, *, kind: str, contact: str, code: str) -> None: ...


class ConsoleOtpSender:
    """Development only: writes the code to the server log instead of sending it.

    Real SMS/email providers implement the same `send` method and are selected with
    OTP_SENDER. The API refuses to use this sender outside development.
    """

    def send(self, *, kind: str, contact: str, code: str) -> None:
        logger.warning("DEV OTP for %s %s: %s", kind, contact, code)


class EmailOtpSender:
    """Sends the code by email. It cannot reach a mobile number: there is no SMS provider yet."""

    kinds = ("email",)

    def __init__(self, sender: EmailSender, *, ttl_seconds: int) -> None:
        self.sender = sender
        self.minutes = max(ttl_seconds // 60, 1)

    def send(self, *, kind: str, contact: str, code: str) -> None:
        if kind != "email":
            raise OtpDeliveryError("email_only")
        message = OutgoingEmail(
            message_id=f"<otp-{uuid.uuid4()}@janawaz>",
            to=contact,
            # No code in the subject: subjects show on lock screens and in server logs.
            subject="JanAwaz login code / लॉग इन कोड",
            text_body=(
                f"Your JanAwaz login code is {code}. It works for {self.minutes} minutes.\n"
                "Do not share it with anyone. If you did not ask for it, ignore this email.\n\n"
                f"आपका JanAwaz लॉग इन कोड {code} है। यह {self.minutes} मिनट तक चलेगा।\n"
                "इसे किसी को न बताएँ। अगर आपने कोड नहीं माँगा, तो इस ईमेल को अनदेखा करें।\n"
            ),
        )
        try:
            self.sender.send(message)
        except EmailDeliveryError as exc:
            raise OtpDeliveryError(exc.code) from exc
