import re

_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_E164 = re.compile(r"^\+[1-9]\d{7,14}$")
_IN_LOCAL = re.compile(r"^[6-9]\d{9}$")


class InvalidContact(ValueError):
    """The email or mobile number is not in a form we accept."""


def normalize_contact(kind: str, value: str) -> str:
    """Return the stored form: lowercase email, or E.164 mobile (bare Indian numbers get +91)."""
    value = value.strip()
    if kind == "email":
        email = value.lower()
        if len(email) > 254 or not _EMAIL.match(email):
            raise InvalidContact("Enter a valid email address")
        return email
    if kind == "mobile":
        digits = re.sub(r"[\s\-().]", "", value)
        if digits.startswith("+"):
            if not _E164.match(digits):
                raise InvalidContact("Enter a valid mobile number")
            return digits
        if digits.startswith("0091"):
            digits = digits[4:]
        elif digits.startswith("91") and len(digits) == 12:
            digits = digits[2:]
        elif digits.startswith("0") and len(digits) == 11:
            digits = digits[1:]
        if not _IN_LOCAL.match(digits):
            raise InvalidContact("Enter a valid mobile number")
        return f"+91{digits}"
    raise InvalidContact("Unknown contact type")
