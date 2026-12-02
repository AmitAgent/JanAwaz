import logging
from typing import Protocol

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
