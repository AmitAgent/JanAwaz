"""Complaint drafting by AI.

The result is a suggestion shown to the citizen. This module never changes a complaint: the
citizen reviews it and saves their own version through the normal draft-update endpoint.
"""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import AuditEvent
from app.services.ai.base import AiProvider, DraftSuggestion
from app.services.audit import record_audit_event
from app.services.complaints import get_own_complaint


class AiRequestError(Exception):
    pass


class ComplaintNotFound(AiRequestError):
    pass


class EmptyText(AiRequestError):
    pass


class TextTooLong(AiRequestError):
    pass


class AiRateLimited(AiRequestError):
    def __init__(self, retry_after: int = 3600):
        super().__init__("Too many AI requests. Try again later.")
        self.retry_after = retry_after


def suggest_draft(
    db: Session,
    provider: AiProvider,
    *,
    user_id: uuid.UUID,
    complaint_id: uuid.UUID,
    text: str,
    language: str | None = None,
    now: datetime | None = None,
) -> DraftSuggestion:
    """Ask the provider for a draft of the citizen's text. Saves nothing but an audit event.

    Raises ComplaintNotFound, EmptyText, TextTooLong, AiRateLimited, AiProviderError,
    AiOutputInvalid.
    """
    settings = get_settings()
    now = now or datetime.now(UTC)
    if get_own_complaint(db, user_id=user_id, complaint_id=complaint_id) is None:
        raise ComplaintNotFound("Complaint not found")
    text = text.strip()
    if not text:
        raise EmptyText("Describe the problem first")
    if len(text) > settings.ai_max_input_chars:
        raise TextTooLong(f"Text is too long (max {settings.ai_max_input_chars} characters)")

    used = db.scalar(
        select(func.count())
        .select_from(AuditEvent)
        .where(
            AuditEvent.actor_user_id == user_id,
            AuditEvent.action == "ai.draft_requested",
            AuditEvent.created_at >= now - timedelta(hours=1),
        )
    )
    if used >= settings.ai_max_requests_per_hour:
        raise AiRateLimited()

    # Recorded (and committed) before the call, so failed calls count toward the limit too.
    # The audit event holds sizes only, never the complaint text.
    record_audit_event(
        db,
        action="ai.draft_requested",
        entity_type="complaint",
        entity_id=complaint_id,
        actor_user_id=user_id,
        metadata={"provider": provider.name, "input_chars": len(text)},
    )
    db.commit()
    return provider.draft_complaint(text=text, language=language)
