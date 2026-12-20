import uuid
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.api.deps import get_current_user_id
from app.db.session import get_db
from app.services import approval
from app.services import complaints as svc
from app.services.complaint_categories import CATEGORIES
from app.services.connections import ConnectionAccessDenied

router = APIRouter(prefix="/complaints", tags=["complaints"])

UserId = Annotated[uuid.UUID, Depends(get_current_user_id)]
Db = Annotated[Session, Depends(get_db)]


class ComplaintCreate(BaseModel):
    connection_id: uuid.UUID | None = None
    category: str | None = Field(default=None, max_length=64)
    title: str | None = Field(default=None, max_length=200)
    description: str | None = Field(default=None, max_length=10000)


class ComplaintUpdate(BaseModel):
    """Only the fields sent are changed. Send null to clear one."""

    category: Literal[*CATEGORIES] | None = None
    title: str | None = Field(default=None, max_length=200)
    description: str | None = Field(default=None, max_length=10000)


class ComplaintOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    connection_id: uuid.UUID | None
    status: str
    category: str | None
    title: str | None
    description: str | None
    created_at: datetime
    approved_at: datetime | None = None


class ReviewConnection(BaseModel):
    discom: str
    ca_number: str


class ReviewMedia(BaseModel):
    id: uuid.UUID
    kind: str
    content_type: str
    size_bytes: int


class ReviewEvidence(BaseModel):
    video_count: int
    audio_count: int
    document_count: int
    assisted_alternative_status: str | None
    evidence_requirement_met: bool


class ReviewOut(BaseModel):
    complaint: ComplaintOut
    connection: ReviewConnection | None
    media: list[ReviewMedia]
    evidence: ReviewEvidence
    ready: bool
    missing: list[str]
    review_hash: str


class ApproveBody(BaseModel):
    """The citizen's explicit approval. `confirm` must be true and `review_hash` must be the one
    returned by GET .../review for the content they actually looked at."""

    review_hash: str = Field(min_length=64, max_length=64)
    confirm: Literal[True]


@router.post("", response_model=ComplaintOut, status_code=201)
def create_complaint(body: ComplaintCreate, user_id: UserId, db: Db) -> ComplaintOut:
    """Start a draft complaint. A connection must be one the user has linked."""
    try:
        complaint = svc.create_draft_complaint(db, user_id=user_id, **body.model_dump())
    except ConnectionAccessDenied as exc:
        raise HTTPException(status_code=404, detail="Connection not found") from exc
    except svc.TooManyDrafts as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    return ComplaintOut.model_validate(complaint)


@router.get("", response_model=list[ComplaintOut])
def list_complaints(user_id: UserId, db: Db) -> list[ComplaintOut]:
    return [ComplaintOut.model_validate(c) for c in svc.list_complaints(db, user_id=user_id)]


@router.get("/{complaint_id}", response_model=ComplaintOut)
def get_complaint(complaint_id: uuid.UUID, user_id: UserId, db: Db) -> ComplaintOut:
    complaint = svc.get_own_complaint(db, user_id=user_id, complaint_id=complaint_id)
    if complaint is None:
        raise HTTPException(status_code=404, detail="Complaint not found")
    return ComplaintOut.model_validate(complaint)


@router.patch("/{complaint_id}", response_model=ComplaintOut)
def update_complaint(
    complaint_id: uuid.UUID, body: ComplaintUpdate, user_id: UserId, db: Db
) -> ComplaintOut:
    """Edit your draft. This is how you accept (and adjust) an AI suggestion."""
    changes = body.model_dump(exclude_unset=True)
    try:
        complaint = svc.update_draft_complaint(
            db, user_id=user_id, complaint_id=complaint_id, changes=changes
        )
    except svc.ComplaintNotEditable as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except svc.UnknownCategory as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if complaint is None:
        raise HTTPException(status_code=404, detail="Complaint not found")
    return ComplaintOut.model_validate(complaint)


@router.get("/{complaint_id}/review", response_model=ReviewOut)
def review_complaint(complaint_id: uuid.UUID, user_id: UserId, db: Db) -> ReviewOut:
    """Everything that would be sent, what is still missing, and the `review_hash` to approve."""
    try:
        r = approval.review(db, user_id=user_id, complaint_id=complaint_id)
    except approval.ComplaintNotFound as exc:
        raise HTTPException(status_code=404, detail="Complaint not found") from exc
    return ReviewOut(
        complaint=ComplaintOut.model_validate(r.complaint),
        connection=(
            ReviewConnection(
                discom=r.connection.discom, ca_number=r.connection.ca_number_normalized
            )
            if r.connection
            else None
        ),
        media=[
            ReviewMedia(id=m.id, kind=m.kind, content_type=m.content_type, size_bytes=m.size_bytes)
            for m in r.media
        ],
        evidence=ReviewEvidence(**r.evidence),
        ready=r.ready,
        missing=r.missing,
        review_hash=r.review_hash,
    )


@router.post("/{complaint_id}/approve", response_model=ComplaintOut)
def approve_complaint(
    complaint_id: uuid.UUID, body: ApproveBody, user_id: UserId, db: Db
) -> ComplaintOut:
    """Explicitly approve the complaint exactly as reviewed. Locks it against further edits."""
    try:
        complaint = approval.approve(
            db, user_id=user_id, complaint_id=complaint_id, review_hash=body.review_hash
        )
    except approval.ComplaintNotFound as exc:
        raise HTTPException(status_code=404, detail="Complaint not found") from exc
    except approval.NotADraft as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except approval.ReviewChanged as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except approval.NotReady as exc:
        raise HTTPException(
            status_code=422, detail={"message": str(exc), "missing": exc.missing}
        ) from exc
    return ComplaintOut.model_validate(complaint)


@router.post("/{complaint_id}/reopen", response_model=ComplaintOut)
def reopen_complaint(complaint_id: uuid.UUID, user_id: UserId, db: Db) -> ComplaintOut:
    """Take an approved complaint back to draft to change it. It must be approved again."""
    try:
        complaint = approval.reopen(db, user_id=user_id, complaint_id=complaint_id)
    except approval.ComplaintNotFound as exc:
        raise HTTPException(status_code=404, detail="Complaint not found") from exc
    except approval.NotApproved as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return ComplaintOut.model_validate(complaint)
