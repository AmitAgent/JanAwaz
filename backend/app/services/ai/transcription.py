"""Transcribe a citizen's own audio recording. Saves nothing but an audit event."""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import AuditEvent
from app.services import media as media_svc
from app.services.ai.base import AiOutputInvalid
from app.services.ai.drafting import AiRateLimited, AiRequestError
from app.services.ai.speech import SpeechProvider, Transcript
from app.services.audit import record_audit_event
from app.services.storage import MediaStorage


class NotAudio(AiRequestError):
    pass


class TranscriptEmpty(AiOutputInvalid):
    """The recording had no recognizable speech."""


def transcribe_media(
    db: Session,
    storage: MediaStorage,
    provider: SpeechProvider,
    *,
    user_id: uuid.UUID,
    media_id: uuid.UUID,
    language: str | None = None,
    now: datetime | None = None,
) -> tuple[Transcript, bool]:
    """Transcribe an audio file the user uploaded. Returns (transcript, was_truncated).

    Raises media_svc.MediaNotFound (also for other users' files), NotAudio, AiRateLimited,
    AiProviderError, AiOutputInvalid.
    """
    settings = get_settings()
    now = now or datetime.now(UTC)
    asset = media_svc.get_own_media(db, user_id=user_id, media_id=media_id)
    if asset.kind != "audio":
        raise NotAudio("Only audio recordings can be transcribed")

    used = db.scalar(
        select(func.count())
        .select_from(AuditEvent)
        .where(
            AuditEvent.actor_user_id == user_id,
            AuditEvent.action == "ai.transcribe_requested",
            AuditEvent.created_at >= now - timedelta(hours=1),
        )
    )
    if used >= settings.speech_max_requests_per_hour:
        raise AiRateLimited()

    # Counted before the call so failed attempts use up the allowance too.
    record_audit_event(
        db,
        action="ai.transcribe_requested",
        entity_type="media_asset",
        entity_id=asset.id,
        actor_user_id=user_id,
        metadata={"provider": provider.name, "size_bytes": asset.size_bytes},
    )
    db.commit()

    audio = b"".join(storage.read(asset.storage_key))
    transcript = provider.transcribe(
        audio=audio,
        content_type=asset.content_type,
        language=language or settings.speech_default_language,
    )
    if not transcript.text:
        raise TranscriptEmpty("No speech was recognized in the recording")
    limit = settings.ai_max_input_chars
    truncated = len(transcript.text) > limit
    if truncated:
        transcript = Transcript(text=transcript.text[:limit], language=transcript.language)
    return transcript, truncated
