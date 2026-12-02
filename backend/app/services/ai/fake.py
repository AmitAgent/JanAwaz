import re

from app.services.ai.base import DraftSuggestion

# Very small keyword rules so development and tests work without any AI service.
_RULES = (
    ("safety_hazard", ("spark", "shock", "fire", "current in", "चिंगारी", "करंट", "आग")),
    ("transformer", ("transformer", "ट्रांसफार्मर", "ट्रांसफॉर्मर")),
    ("line_damage", ("wire", "pole", "line down", "तार", "खंभा", "पोल")),
    ("meter", ("meter", "मीटर")),
    ("billing", ("bill", "overcharg", "बिल")),
    ("voltage_fluctuation", ("voltage", "fluctuat", "वोल्टेज")),
    ("new_connection", ("new connection", "नया कनेक्शन")),
    ("no_power", ("no power", "no electricity", "power cut", "light", "बिजली नहीं", "बिजली गुल")),
)


class FakeProvider:
    """Deterministic stand-in. Development and tests only."""

    name = "fake"

    def draft_complaint(self, *, text: str, language: str | None) -> DraftSuggestion:
        clean = " ".join(text.split())
        lowered = clean.lower()
        category = "other"
        for name, words in _RULES:
            if any(w in lowered for w in words):
                category = name
                break
        first = re.split(r"(?<=[.!?।])\s", clean, maxsplit=1)[0]
        title = first[:80].rstrip(" .") or "Electricity complaint"
        missing = []
        if not any(
            w in lowered for w in ("near", "landmark", "road", "street", "village", "mohalla")
        ):
            missing.append("What is the exact address or a nearby landmark?")
        if not any(w in lowered for w in ("since", "days", "hours", "morning", "yesterday", "से")):
            missing.append("Since when has this problem been happening?")
        return DraftSuggestion(
            title=title,
            category=category,
            description=clean,
            missing_details=missing,
        )
