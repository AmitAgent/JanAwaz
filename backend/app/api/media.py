import uuid
from collections.abc import Iterator
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.api.deps import get_current_user_id, get_storage
from app.db.session import get_db
from app.services import media as svc
from app.services.storage import MediaStorage

router = APIRouter(tags=["media"])

UserId = Annotated[uuid.UUID, Depends(get_current_user_id)]
Db = Annotated[Session, Depends(get_db)]
Storage = Annotated[MediaStorage, Depends(get_storage)]

_STATUS = {
    svc.ComplaintNotFound: 404,
    svc.MediaNotFound: 404,
    svc.ComplaintLocked: 409,
    svc.EvidenceConflict: 409,
    svc.DuplicateEvidence: 409,
    svc.MediaLimitReached: 409,
    svc.VideoCannotBeDeleted: 403,
    svc.MediaTooLarge: 413,
    svc.StorageQuotaReached: 413,
    svc.UnsupportedMedia: 415,
    svc.InvalidMedia: 422,
}


def _http(exc: svc.MediaError) -> HTTPException:
    return HTTPException(status_code=_STATUS.get(type(exc), 400), detail=str(exc))


class MediaOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    complaint_id: uuid.UUID
    kind: str
    content_type: str
    size_bytes: int
    created_at: datetime


class ExceptionRequest(BaseModel):
    reason: str = Field(min_length=1, max_length=1000)


class ExceptionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    complaint_id: uuid.UUID
    status: str


class EvidenceOut(BaseModel):
    video_count: int
    audio_count: int
    document_count: int
    assisted_alternative_status: str | None
    evidence_requirement_met: bool


@router.post("/complaints/{complaint_id}/media", response_model=MediaOut, status_code=201)
def upload_media(
    complaint_id: uuid.UUID,
    user_id: UserId,
    db: Db,
    storage: Storage,
    kind: Annotated[Literal["video", "audio", "document"], Form()],
    file: Annotated[UploadFile, File()],
    client_captured_at: Annotated[datetime | None, Form()] = None,
) -> MediaOut:
    try:
        asset = svc.add_media(
            db,
            storage,
            user_id=user_id,
            complaint_id=complaint_id,
            kind=kind,
            stream=file.file,
            client_captured_at=client_captured_at,
        )
    except svc.MediaError as exc:
        raise _http(exc) from exc
    return MediaOut.model_validate(asset)


@router.get("/complaints/{complaint_id}/media", response_model=list[MediaOut])
def list_complaint_media(complaint_id: uuid.UUID, user_id: UserId, db: Db) -> list[MediaOut]:
    try:
        return [
            MediaOut.model_validate(a)
            for a in svc.list_media(db, user_id=user_id, complaint_id=complaint_id)
        ]
    except svc.MediaError as exc:
        raise _http(exc) from exc


@router.get("/media/{media_id}/content")
def download_media(
    media_id: uuid.UUID, user_id: UserId, db: Db, storage: Storage
) -> StreamingResponse:
    try:
        asset = svc.get_own_media(db, user_id=user_id, media_id=media_id)
    except svc.MediaError as exc:
        raise _http(exc) from exc

    def body() -> Iterator[bytes]:
        yield from storage.read(asset.storage_key)

    return StreamingResponse(
        body(),
        media_type=asset.content_type,
        headers={
            # Never let a browser render an uploaded file as a page.
            "Content-Disposition": f'attachment; filename="{asset.id}"',
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
        },
    )


@router.delete("/media/{media_id}", status_code=204)
def delete_media(media_id: uuid.UUID, user_id: UserId, db: Db, storage: Storage) -> Response:
    try:
        svc.delete_media(db, storage, user_id=user_id, media_id=media_id)
    except svc.MediaError as exc:
        raise _http(exc) from exc
    return Response(status_code=204)


@router.post(
    "/complaints/{complaint_id}/evidence-exception", response_model=ExceptionOut, status_code=201
)
def request_exception(
    complaint_id: uuid.UUID, body: ExceptionRequest, user_id: UserId, db: Db
) -> ExceptionOut:
    try:
        exc = svc.request_evidence_exception(
            db, user_id=user_id, complaint_id=complaint_id, reason=body.reason
        )
    except svc.MediaError as e:
        raise _http(e) from e
    return ExceptionOut.model_validate(exc)


@router.get("/complaints/{complaint_id}/evidence", response_model=EvidenceOut)
def get_evidence(complaint_id: uuid.UUID, user_id: UserId, db: Db) -> EvidenceOut:
    try:
        return EvidenceOut(**svc.evidence_summary(db, user_id=user_id, complaint_id=complaint_id))
    except svc.MediaError as exc:
        raise _http(exc) from exc
