import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import get_ai_provider, get_current_user_id
from app.db.session import get_db
from app.services.ai import AiOutputInvalid, AiProvider, AiProviderError, DraftSuggestion
from app.services.ai import drafting as svc

router = APIRouter(tags=["ai"])

UserId = Annotated[uuid.UUID, Depends(get_current_user_id)]
Db = Annotated[Session, Depends(get_db)]
Provider = Annotated[AiProvider, Depends(get_ai_provider)]


class DraftRequest(BaseModel):
    text: str = Field(min_length=1, max_length=20000)
    language: str | None = Field(default=None, max_length=16)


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
