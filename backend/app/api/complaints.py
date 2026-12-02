import uuid
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.api.deps import get_current_user_id
from app.db.session import get_db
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


@router.post("", response_model=ComplaintOut, status_code=201)
def create_complaint(body: ComplaintCreate, user_id: UserId, db: Db) -> ComplaintOut:
    """Start a draft complaint. A connection must be one the user has linked."""
    try:
        complaint = svc.create_draft_complaint(db, user_id=user_id, **body.model_dump())
    except ConnectionAccessDenied as exc:
        raise HTTPException(status_code=404, detail="Connection not found") from exc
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
