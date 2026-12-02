"""Verified official recipients (Phase 6).

The rule: JanAwaz never invents or guesses where a complaint goes. A recipient exists only if a
person added it to the recipients file with the official page it was checked against and the date
it was checked. An entry that is incomplete or malformed is ignored (fail closed), never repaired.

File format (JSON):

    {"version": 1, "recipients": [{
        "id": "sbpdcl-central",            # short unique id
        "discom": "SBPDCL",                 # SBPDCL | NBPDCL
        "categories": ["*"],                # "*" = any category, or a list from the category list
        "level": 1,                         # optional, default 1; 2+ = an escalation office
        "name": "Name of the office",
        "email": "address@example.org",
        "official_source_url": "https://...",   # the official page the address was checked against
        "verified_on": "2026-12-02",            # ISO date of the check
        "verified_by": "who checked it",
        "active": true,
        "test_only": false                      # true: usable only when APP_ENV=development
    }]}
"""

import json
import logging
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from app.core.config import get_settings
from app.models.connection import DISCOMS
from app.services.complaint_categories import CATEGORIES

logger = logging.getLogger("janawaz.recipients")

DEFAULT_FILE = Path(__file__).resolve().parents[1] / "data" / "recipients.json"
MAX_LEVEL = 5
_EMAIL_RE = re.compile(r"^[^@\s,;<>]+@[^@\s,;<>]+\.[^@\s,;<>]+$")


class RecipientUnavailable(Exception):
    """No single verified recipient exists for this DISCOM and category."""


@dataclass(frozen=True)
class Recipient:
    id: str
    discom: str
    categories: tuple[str, ...]
    level: int
    name: str
    email: str
    official_source_url: str | None
    verified_on: date
    verified_by: str
    test_only: bool

    def covers(self, category: str) -> bool:
        return "*" in self.categories or category in self.categories


def _parse(entry: dict) -> Recipient:
    """Turn one file entry into a Recipient, or raise ValueError saying why it is unusable."""
    if not isinstance(entry, dict):
        raise ValueError("entry is not an object")
    rid = str(entry.get("id") or "").strip()
    if not rid or len(rid) > 64:
        raise ValueError("missing or too long id")
    discom = entry.get("discom")
    if discom not in DISCOMS:
        raise ValueError("unknown discom")
    categories = entry.get("categories")
    if (
        not isinstance(categories, list)
        or not categories
        or any(c != "*" and c not in CATEGORIES for c in categories)
    ):
        raise ValueError("categories must be a non-empty list of known categories or '*'")
    level = entry.get("level", 1)
    if type(level) is not int or not 1 <= level <= MAX_LEVEL:
        raise ValueError(f"level must be a whole number from 1 to {MAX_LEVEL}")
    name = str(entry.get("name") or "").strip()
    if not name:
        raise ValueError("missing name")
    email = str(entry.get("email") or "").strip().lower()
    if not _EMAIL_RE.match(email):
        raise ValueError("invalid email")
    test_only = entry.get("test_only") is True
    source = str(entry.get("official_source_url") or "").strip() or None
    if not test_only and not (source and source.startswith("https://")):
        raise ValueError("a real recipient needs an https official_source_url")
    try:
        verified_on = date.fromisoformat(str(entry.get("verified_on")))
    except ValueError as exc:
        raise ValueError("verified_on must be an ISO date") from exc
    verified_by = str(entry.get("verified_by") or "").strip()
    if not verified_by:
        raise ValueError("missing verified_by")
    if entry.get("active") is not True:
        raise ValueError("not active")
    return Recipient(
        id=rid,
        discom=discom,
        categories=tuple(categories),
        level=level,
        name=name,
        email=email,
        official_source_url=source,
        verified_on=verified_on,
        verified_by=verified_by,
        test_only=test_only,
    )


def load_recipients() -> list[Recipient]:
    """All usable recipients. Bad entries are skipped and logged; a bad file gives none."""
    settings = get_settings()
    path = Path(settings.recipients_file) if settings.recipients_file else DEFAULT_FILE
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        entries = data["recipients"]
        if not isinstance(entries, list):
            raise ValueError("'recipients' must be a list")
    except (OSError, ValueError, KeyError, TypeError):
        logger.error("Recipients file %s is missing or unreadable: no recipients", path)
        return []
    usable: list[Recipient] = []
    seen: set[str] = set()
    for entry in entries:
        try:
            recipient = _parse(entry)
        except ValueError as exc:
            if not (isinstance(entry, dict) and entry.get("active") is False):
                logger.warning("Ignoring recipient entry %r: %s", _label(entry), exc)
            continue
        if recipient.id in seen:
            logger.warning("Ignoring duplicate recipient id %r", recipient.id)
            continue
        if recipient.test_only and settings.app_env != "development":
            continue  # test recipients never work outside development
        seen.add(recipient.id)
        usable.append(recipient)
    return usable


def _label(entry: object) -> str:
    return str(entry.get("id")) if isinstance(entry, dict) else "?"


def resolve_recipient(*, discom: str, category: str, level: int = 1) -> Recipient:
    """The one verified recipient for this DISCOM, category and level (default: first authority).

    A recipient for the exact category beats a catch-all ('*'). If two recipients tie, the answer
    is "unavailable": JanAwaz does not guess between them. Escalation offices carry `level` 2 or
    more, so they are never candidates for a first submission.
    """
    candidates = [
        r
        for r in load_recipients()
        if r.discom == discom and r.level == level and r.covers(category)
    ]
    specific = [r for r in candidates if "*" not in r.categories]
    pool = specific or candidates
    if len(pool) != 1:
        raise RecipientUnavailable("No single verified recipient for this DISCOM and category")
    return pool[0]


def resolve_recipient_by_id(
    recipient_id: str | None, *, discom: str, category: str, level: int
) -> Recipient:
    """The verified recipient that a rule names for an escalation level.

    Fail closed: the id must exist, belong to the same DISCOM, cover the category and be marked
    for exactly this level. Anything else is "unavailable"; nothing is guessed or substituted.
    """
    for r in load_recipients():
        if r.id == recipient_id:
            if r.discom == discom and r.level == level and r.covers(category):
                return r
            break
    raise RecipientUnavailable("The rule's recipient is not a verified match for this level")
