"""AI provider interface. AI output is a *suggestion*: nothing here saves, submits or authorizes."""

from typing import Protocol

from pydantic import BaseModel, Field, field_validator

from app.services.complaint_categories import CATEGORIES


class AiProviderError(Exception):
    """The provider could not be reached or refused the request."""


class AiOutputInvalid(Exception):
    """The provider answered, but not in the shape we require."""


class DraftSuggestion(BaseModel):
    """A suggested complaint draft. Always shown to the citizen, who edits and approves it."""

    title: str = Field(min_length=1, max_length=200)
    category: str
    description: str = Field(min_length=1, max_length=5000)
    # Questions that would make the complaint stronger (location, since when, ...).
    missing_details: list[str] = Field(default_factory=list, max_length=5)

    @field_validator("category")
    @classmethod
    def _known_category(cls, v: str) -> str:
        return v if v in CATEGORIES else "other"

    @field_validator("missing_details")
    @classmethod
    def _short_questions(cls, v: list[str]) -> list[str]:
        return [q.strip()[:200] for q in v if q.strip()]


class AiProvider(Protocol):
    name: str

    def draft_complaint(self, *, text: str, language: str | None) -> DraftSuggestion: ...
