import pytest

from app.services.contacts import InvalidContact, normalize_contact


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("  Asha@Example.COM ", "asha@example.com"),
    ],
)
def test_email_is_lowercased_and_trimmed(raw, expected):
    assert normalize_contact("email", raw) == expected


@pytest.mark.parametrize("raw", ["", "nope", "a@b", "a b@c.com", "@x.com"])
def test_bad_emails_rejected(raw):
    with pytest.raises(InvalidContact):
        normalize_contact("email", raw)


@pytest.mark.parametrize(
    "raw",
    [
        "9876543210",
        "98765 43210",
        "+91 98765-43210",
        "09876543210",
        "919876543210",
        "0091 9876543210",
    ],
)
def test_indian_mobile_forms_normalize_to_e164(raw):
    assert normalize_contact("mobile", raw) == "+919876543210"


def test_international_e164_kept():
    assert normalize_contact("mobile", "+44 7911 123456") == "+447911123456"


@pytest.mark.parametrize("raw", ["", "12345", "5876543210", "+0123456789", "98765x3210", "+12"])
def test_bad_mobiles_rejected(raw):
    with pytest.raises(InvalidContact):
        normalize_contact("mobile", raw)


def test_unknown_kind_rejected():
    with pytest.raises(InvalidContact):
        normalize_contact("fax", "123")
