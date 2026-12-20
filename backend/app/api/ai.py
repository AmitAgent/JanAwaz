import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import get_ai_provider, get_current_user_id, get_speech_provider, get_storage
from app.db.session import get_db
from app.services import media as media_svc
from app.services.ai import AiOutputInvalid, AiProvider, AiProviderError, DraftSuggestion
from app.services.ai import drafting as svc
from app.services.ai import transcription as tsvc
from app.services.ai.speech import SpeechProvider
from app.services.storage import MediaStorage

router = APIRouter(tags=["ai"])

# A language code like "hi", "en-IN" or "bho". It is placed in the AI instructions, so free text
# is not allowed here.
LANGUAGE_PATTERN = r"^[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8})?$"

UserId = Annotated[uuid.UUID, Depends(get_current_user_id)]
Db = Annotated[Session, Depends(get_db)]
Provider = Annotated[AiProvider, Depends(get_ai_provider)]
Speech = Annotated[SpeechProvider, Depends(get_speech_provider)]
Storage = Annotated[MediaStorage, Depends(get_storage)]


class DraftRequest(BaseModel):
    text: str = Field(min_length=1, max_length=20000)
    language: str | None = Field(default=None, max_length=16, pattern=LANGUAGE_PATTERN)


class DraftResponse(BaseModel):
    """A suggestion only: nothing has been saved. Save it with PATCH /complaints/{id}."""

    suggestion: DraftSuggestion
    ai_generated: bool = True


@router.post("/complaints/{complaint_id}/ai/draft", response_model=DraftResponse)
def draft_complaint(
    complaint_id: uuid.UUID, body: DraftRequest, user_id: UserId, db: Db, provider: Provider
) -> DraftResponse:
    try:
        suggestion = svc.suggest_draft(
            db,
            provider,
            user_id=user_id,
            complaint_id=complaint_id,
            text=body.text,
            language=body.language,
        )
    except svc.ComplaintNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except svc.EmptyText as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except svc.TextTooLong as exc:
        raise HTTPException(status_code=413, detail=str(exc)) from exc
    except svc.AiRateLimited as exc:
        raise HTTPException(
            status_code=429, detail=str(exc), headers={"Retry-After": str(exc.retry_after)}
        ) from exc
    except (AiProviderError, AiOutputInvalid) as exc:
        # Never leak provider details; the citizen can still write the complaint by hand.
        raise HTTPException(
            status_code=502, detail="AI assistance failed. You can write the complaint yourself."
        ) from exc
    return DraftResponse(suggestion=suggestion)


class TranscribeRequest(BaseModel):
    language: str | None = Field(default=None, max_length=16, pattern=LANGUAGE_PATTERN)


class TranscribeResponse(BaseModel):
    """What the recording seems to say. Review and correct it before using it."""

    text: str
    language: str | None
    truncated: bool
    ai_generated: bool = True


@router.post("/media/{media_id}/ai/transcribe", response_model=TranscribeResponse)
def transcribe(
    media_id: uuid.UUID,
    user_id: UserId,
    db: Db,
    storage: Storage,
    provider: Speech,
    body: TranscribeRequest | None = None,
) -> TranscribeResponse:
    try:
        transcript, truncated = tsvc.transcribe_media(
            db,
            storage,
            provider,
            user_id=user_id,
            media_id=media_id,
            language=body.language if body else None,
        )
    except media_svc.MediaNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except tsvc.NotAudio as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except svc.AiRateLimited as exc:
        raise HTTPException(
            status_code=429, detail=str(exc), headers={"Retry-After": str(exc.retry_after)}
        ) from exc
    except tsvc.TranscriptEmpty as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except (AiProviderError, AiOutputInvalid) as exc:
        raise HTTPException(
            status_code=502, detail="Transcription failed. You can type the complaint instead."
        ) from exc
    return TranscribeResponse(
        text=transcript.text, language=transcript.language, truncated=truncated
    )
