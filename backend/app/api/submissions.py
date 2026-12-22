import uuid
from datetime import date, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.api.deps import get_current_user_id, get_email_sender, get_storage, require_sending_enabled
from app.db.session import get_db
from app.services import submission as svc
from app.services.email_sender import EmailSender
from app.services.recipients import RecipientUnavailable
from app.services.storage import MediaStorage

router = APIRouter(prefix="/complaints", tags=["submission"])

UserId = Annotated[uuid.UUID, Depends(get_current_user_id)]
Db = Annotated[Session, Depends(get_db)]
Sender = Annotated[EmailSender, Depends(get_email_sender)]
Storage = Annotated[MediaStorage, Depends(get_storage)]


class PreviewRecipient(BaseModel):
    id: str
    name: str
    email: str
    official_source_url: str | None
    verified_on: date


class AttachmentOut(BaseModel):
    kind: str
    content_type: str
    size_bytes: int
    sha256: str
    attached: bool


class PreviewOut(BaseModel):
    """What would be sent and to whom. `send_hash` is what the citizen confirms."""

    complaint_status: str
    recipient: PreviewRecipient | None
    attachments: list[AttachmentOut]
    can_submit: bool
    blockers: list[str]
    send_hash: str | None


class SubmitBody(BaseModel):
    """The citizen's explicit confirmation of this exact complaint, recipient and attachments."""

    send_hash: str = Field(min_length=64, max_length=64)
    confirm: Literal[True]


class EventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    kind: str
    source: str
    official_reference: str | None
    note: str | None
    created_at: datetime


class SubmissionOut(BaseModel):
    """`status = sent` means the email provider accepted it, NOT that the authority registered it.
    Only `acknowledged` (an `official_acknowledged` event) says the authority responded, and today
    that is reported by the citizen."""

    id: uuid.UUID
    complaint_id: uuid.UUID
    level: int  # 1 = the first complaint, 2 and up = an escalation
    escalation_id: uuid.UUID | None
    status: str
    reference: str
    recipient_name: str
    recipient_email: str
    recipient_source_url: str | None
    recipient_verified_on: date | None
    attachments: list[AttachmentOut]
    sent_at: datetime | None
    error_code: str | None
    created_at: datetime
    acknowledged: bool
    delivery_problem: bool
    events: list[EventOut]


class AcknowledgementBody(BaseModel):
    kind: Literal["official_acknowledged", "official_reply"]
    official_reference: str | None = Field(default=None, max_length=100)
    note: str | None = Field(default=None, max_length=1000)


def _out(view: svc.SubmissionView) -> SubmissionOut:
    s = view.submission
    return SubmissionOut(
        id=s.id,
        complaint_id=s.complaint_id,
        level=s.level,
        escalation_id=s.escalation_id,
        status=s.status,
        reference=s.reference,
        recipient_name=s.recipient_name,
        recipient_email=s.recipient_email,
        recipient_source_url=s.recipient_source_url,
        recipient_verified_on=s.recipient_verified_on,
        attachments=[AttachmentOut(**a) for a in s.attachment_manifest],
        sent_at=s.sent_at,
        error_code=s.error_code,
        created_at=s.created_at,
        acknowledged=view.acknowledged,
        delivery_problem=view.delivery_problem,
        events=[EventOut.model_validate(e) for e in view.events],
    )


@router.get("/{complaint_id}/submission-preview", response_model=PreviewOut)
def submission_preview(complaint_id: uuid.UUID, user_id: UserId, db: Db) -> PreviewOut:
    """Who the complaint would go to, what goes with it, and what (if anything) blocks sending."""
    try:
        p = svc.preview(db, user_id=user_id, complaint_id=complaint_id)
    except svc.ComplaintNotFound as exc:
        raise HTTPException(status_code=404, detail="Complaint not found") from exc
    return PreviewOut(
        complaint_status=p.complaint.status,
        recipient=(
            PreviewRecipient(
                id=p.recipient.id,
                name=p.recipient.name,
                email=p.recipient.email,
                official_source_url=p.recipient.official_source_url,
                verified_on=p.recipient.verified_on,
            )
            if p.recipient
            else None
        ),
        attachments=[AttachmentOut(**a) for a in p.manifest],
        can_submit=p.can_submit,
        blockers=p.blockers,
        send_hash=p.send_hash,
    )


@router.post(
    "/{complaint_id}/submissions",
    response_model=SubmissionOut,
    status_code=201,
    dependencies=[Depends(require_sending_enabled)],
)
def submit_complaint(
    complaint_id: uuid.UUID,
    body: SubmitBody,
    idempotency_key: Annotated[str, Header()],
    response: Response,
    user_id: UserId,
    db: Db,
    sender: Sender,
    storage: Storage,
) -> SubmissionOut:
    """Send the approved complaint, once. Repeating the same `Idempotency-Key` never sends twice."""
    try:
        result = svc.submit(
            db,
            sender,
            storage,
            user_id=user_id,
            complaint_id=complaint_id,
            idempotency_key=idempotency_key,
            send_hash=body.send_hash,
        )
    except svc.ComplaintNotFound as exc:
        raise HTTPException(status_code=404, detail="Complaint not found") from exc
    except (svc.InvalidIdempotencyKey, svc.IdempotencyKeyReused) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except (
        svc.NotApproved,
        svc.AlreadySubmitted,
        svc.ApprovalOutdated,
        svc.SendChanged,
        svc.SubmissionInProgress,
    ) as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except svc.NotReady as exc:
        raise HTTPException(
            status_code=422, detail={"message": str(exc), "missing": exc.missing}
        ) from exc
    except svc.RateLimited as exc:
        raise HTTPException(
            status_code=429, detail=str(exc), headers={"Retry-After": str(exc.retry_after)}
        ) from exc
    except RecipientUnavailable as exc:
        # A setup problem, not the citizen's: nothing is guessed and nothing is sent.
        raise HTTPException(
            status_code=503, detail="Sending to this electricity company is not available yet"
        ) from exc
    except svc.SubmissionFailed as exc:
        raise HTTPException(
            status_code=502,
            detail={
                "message": "The complaint could not be sent. You can try again.",
                "submission_id": str(exc.submission.id),
            },
        ) from exc

    if result.replayed:
        status = result.submission.status
        if status == "failed":
            raise HTTPException(
                status_code=409,
                detail="That attempt failed. Submit again with a new Idempotency-Key.",
            )
        if status == "pending":
            raise HTTPException(status_code=409, detail="That submission is still in progress.")
        response.status_code = 200
    views = svc.list_submissions(db, user_id=user_id, complaint_id=complaint_id)
    return _out(next(v for v in views if v.submission.id == result.submission.id))


@router.get("/{complaint_id}/submissions", response_model=list[SubmissionOut])
def list_submissions(complaint_id: uuid.UUID, user_id: UserId, db: Db) -> list[SubmissionOut]:
    """Every sending attempt for this complaint, with delivery and acknowledgement events."""
    try:
        views = svc.list_submissions(db, user_id=user_id, complaint_id=complaint_id)
    except svc.ComplaintNotFound as exc:
        raise HTTPException(status_code=404, detail="Complaint not found") from exc
    return [_out(v) for v in views]


@router.post("/{complaint_id}/acknowledgements", response_model=EventOut, status_code=201)
def report_acknowledgement(
    complaint_id: uuid.UUID, body: AcknowledgementBody, user_id: UserId, db: Db
) -> EventOut:
    """Report that the authority acknowledged or replied. Stored as citizen-reported."""
    try:
        event = svc.record_citizen_event(
            db,
            user_id=user_id,
            complaint_id=complaint_id,
            kind=body.kind,
            official_reference=body.official_reference,
            note=body.note,
        )
    except svc.ComplaintNotFound as exc:
        raise HTTPException(status_code=404, detail="Complaint not found") from exc
    except svc.NoSentSubmission as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return EventOut.model_validate(event)
