import uuid
from datetime import date, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.deps import get_current_user_id
from app.db.session import get_db
from app.services import reminders as svc

router = APIRouter(tags=["reminders"])

UserId = Annotated[uuid.UUID, Depends(get_current_user_id)]
Db = Annotated[Session, Depends(get_db)]


class ReminderOut(BaseModel):
    """A notice that a verified response time has passed. It is only a notice: nothing was sent
    to the authority. `email_status` is about the optional email copy to the citizen."""

    id: uuid.UUID
    complaint_id: uuid.UUID
    reference: str
    level: int
    authority_name: str
    response_days: int
    due_at: datetime
    rule_source_url: str | None
    rule_verified_on: date | None
    email_status: str
    created_at: datetime


def _out(view: svc.ReminderView) -> ReminderOut:
    r = view.reminder
    return ReminderOut(
        id=r.id,
        complaint_id=r.complaint_id,
        reference=view.reference,
        level=r.level,
        authority_name=r.authority_name,
        response_days=r.response_days,
        due_at=r.due_at,
        rule_source_url=r.rule_source_url,
        rule_verified_on=r.rule_verified_on,
        email_status=r.email_status,
        created_at=r.created_at,
    )


@router.get("/reminders", response_model=list[ReminderOut])
def my_reminders(user_id: UserId, db: Db) -> list[ReminderOut]:
    """All of the citizen's own reminders, newest first."""
    return [_out(v) for v in svc.list_reminders(db, user_id=user_id)]


@router.get("/complaints/{complaint_id}/reminders", response_model=list[ReminderOut])
def complaint_reminders(complaint_id: uuid.UUID, user_id: UserId, db: Db) -> list[ReminderOut]:
    try:
        views = svc.list_reminders(db, user_id=user_id, complaint_id=complaint_id)
    except svc.ComplaintNotFound as exc:
        raise HTTPException(status_code=404, detail="Complaint not found") from exc
    return [_out(v) for v in views]
