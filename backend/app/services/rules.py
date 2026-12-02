"""Verified response rules and escalation levels (Phase 7, slice 1).

The rule: JanAwaz never invents how long an authority has to answer, or who the next authority is.
A rule exists only if a person added it to the rules file with the official page it was checked
against and the date it was checked. An entry that is incomplete or malformed is ignored (fail
closed), never repaired. With no rule there is no deadline, so later slices (reminders,
escalation) do nothing for that complaint.

File format (JSON):

    {"version": 1, "rules": [{
        "id": "sbpdcl-first",               # short unique id
        "discom": "SBPDCL",                 # SBPDCL | NBPDCL
        "categories": ["*"],                # "*" = any category, or a list from the category list
        "level": 1,                         # 1 = first authority, 2 = first escalation, ...
        "authority_name": "Name of the authority at this level",
        "response_days": 15,                # calendar days the authority has to respond (1-365)
        "recipient_id": "sbpdcl-central",   # optional: id in the recipients file for this level
        "official_source_url": "https://...",   # the official page the deadline was checked against
        "verified_on": "2026-12-02",            # ISO date of the check
        "verified_by": "who checked it",
        "active": true,
        "test_only": false                      # true: usable only when APP_ENV=development
    }]}
"""

import json
import logging
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

from app.core.config import get_settings
from app.models.connection import DISCOMS
from app.services.complaint_categories import CATEGORIES

logger = logging.getLogger("janawaz.rules")

DEFAULT_FILE = Path(__file__).resolve().parents[1] / "data" / "rules.json"
MAX_RESPONSE_DAYS = 365
MAX_LEVEL = 5


class RuleUnavailable(Exception):
    """No single verified rule exists for this DISCOM, category and level."""


@dataclass(frozen=True)
class Rule:
    id: str
    discom: str
    categories: tuple[str, ...]
    level: int
    authority_name: str
    response_days: int
    recipient_id: str | None
    official_source_url: str | None
    verified_on: date
    verified_by: str
    test_only: bool

    def covers(self, category: str) -> bool:
        return "*" in self.categories or category in self.categories

    def due_at(self, started_at: datetime) -> datetime:
        """When this level's response is due, counted from when the level's clock started."""
        return started_at + timedelta(days=self.response_days)


def _parse(entry: dict) -> Rule:
    """Turn one file entry into a Rule, or raise ValueError saying why it is unusable."""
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
    level = entry.get("level")
    if type(level) is not int or not 1 <= level <= MAX_LEVEL:
        raise ValueError(f"level must be a whole number from 1 to {MAX_LEVEL}")
    name = str(entry.get("authority_name") or "").strip()
    if not name:
        raise ValueError("missing authority_name")
    days = entry.get("response_days")
    if type(days) is not int or not 1 <= days <= MAX_RESPONSE_DAYS:
        raise ValueError(f"response_days must be a whole number from 1 to {MAX_RESPONSE_DAYS}")
    recipient_id = str(entry.get("recipient_id") or "").strip() or None
    test_only = entry.get("test_only") is True
    source = str(entry.get("official_source_url") or "").strip() or None
    if not test_only and not (source and source.startswith("https://")):
        raise ValueError("a real rule needs an https official_source_url")
    try:
        verified_on = date.fromisoformat(str(entry.get("verified_on")))
    except ValueError as exc:
        raise ValueError("verified_on must be an ISO date") from exc
    verified_by = str(entry.get("verified_by") or "").strip()
    if not verified_by:
        raise ValueError("missing verified_by")
    if entry.get("active") is not True:
        raise ValueError("not active")
    return Rule(
        id=rid,
        discom=discom,
        categories=tuple(categories),
        level=level,
        authority_name=name,
        response_days=days,
        recipient_id=recipient_id,
        official_source_url=source,
        verified_on=verified_on,
        verified_by=verified_by,
        test_only=test_only,
    )


def _label(entry: object) -> str:
    return str(entry.get("id")) if isinstance(entry, dict) else "?"


def load_rules() -> list[Rule]:
    """All usable rules. Bad entries are skipped and logged; a bad file gives none."""
    settings = get_settings()
    path = Path(settings.rules_file) if settings.rules_file else DEFAULT_FILE
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        entries = data["rules"]
        if not isinstance(entries, list):
            raise ValueError("'rules' must be a list")
    except (OSError, ValueError, KeyError, TypeError):
        logger.error("Rules file %s is missing or unreadable: no rules", path)
        return []
    usable: list[Rule] = []
    seen: set[str] = set()
    for entry in entries:
        try:
            rule = _parse(entry)
        except ValueError as exc:
            if not (isinstance(entry, dict) and entry.get("active") is False):
                logger.warning("Ignoring rule entry %r: %s", _label(entry), exc)
            continue
        if rule.id in seen:
            logger.warning("Ignoring duplicate rule id %r", rule.id)
            continue
        if rule.test_only and settings.app_env != "development":
            continue  # test rules never work outside development
        seen.add(rule.id)
        usable.append(rule)
    return usable


def resolve_rule(*, discom: str, category: str, level: int = 1) -> Rule:
    """The one verified rule for this DISCOM, category and level.

    A rule for the exact category beats a catch-all ('*'). If two rules tie, the answer is
    "unavailable": JanAwaz does not guess between them.
    """
    candidates = [
        r for r in load_rules() if r.discom == discom and r.level == level and r.covers(category)
    ]
    specific = [r for r in candidates if "*" not in r.categories]
    pool = specific or candidates
    if len(pool) != 1:
        raise RuleUnavailable("No single verified rule for this DISCOM, category and level")
    return pool[0]


def escalation_chain(*, discom: str, category: str) -> list[Rule]:
    """The verified levels 1, 2, 3... in order, stopping at the first level with no single rule.

    A gap ends the chain: JanAwaz never skips a level it has no verified rule for.
    """
    chain: list[Rule] = []
    for level in range(1, MAX_LEVEL + 1):
        try:
            chain.append(resolve_rule(discom=discom, category=category, level=level))
        except RuleUnavailable:
            break
    return chain
