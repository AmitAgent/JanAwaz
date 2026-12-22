import uuid
from datetime import date, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import get_current_user_id, get_email_sender, get_storage, require_sending_enabled
from app.api.submissions import AttachmentOut, PreviewRecipient, SubmissionOut
from app.api.submissions import _out as _submission_out
from app.db.session import get_db
from app.services import escalation as svc
from app.services import submission as sub
from app.services.email_sender import EmailSender
from app.services.recipients import RecipientUnavailable
from app.services.storage import MediaStorage

router = APIRouter(tags=["escalation"])

UserId = Annotated[uuid.UUID, Depends(get_current_user_id)]
Db = Annotated[Session, Depends(get_db)]
Sender = Annotated[EmailSender, Depends(get_email_sender)]
Storage = Annotated[MediaStorage, Depends(get_storage)]

NOT_FOUND = (svc.EscalationNotFound, sub.ComplaintNotFound)
CONFLICT = (
    svc.NotSubmitted,
    svc.NotADraft,
    svc.NotApproved,
    svc.ReviewChanged,
    sub.AlreadySubmitted,
    sub.ApprovalOutdated,
    sub.SendChanged,
    sub.SubmissionInProgress,
)


class EligibilityOut(BaseModel):
    """Whether the complaint can be escalated now. Nothing is created by asking."""

    can_escalate: bool
    next_level: int | None
    blockers: list[str]
    previous_authority_name: str | None
    response_days: int | None
    due_at: datetime | None
    next_authority_name: str | None
    delivery_problem: bool
    existing_escalation_id: uuid.UUID | None


class EscalationFacts(BaseModel):
    level: int
    previous_reference: str
    previous_sent_at: datetime
    previous_authority_name: str
    previous_response_days: int
    previous_due_at: datetime
    previous_rule_id: str
    previous_source_url: str | None
    previous_verified_on: date
    next_rule_id: str
    next_authority_name: str


class EscalationOut(BaseModel):
    """What the citizen reviews. `facts` is what the message will say; `review_hash` is what they
    send back to approve exactly this. Once approved or sent, `facts` is the approved copy."""

    id: uuid.UUID
    complaint_id: uuid.UUID
    level: int
    status: str
    note: str | None
    facts: EscalationFacts | None
    review_hash: str | None
    blockers: list[str]
    delivery_problem: bool
    approved_at: datetime | None
    created_at: datetime


class CreateBody(BaseModel):
    note: str | None = Field(default=None, max_length=svc.MAX_NOTE_CHARS)


class NoteBody(BaseModel):
    note: str | None = Field(max_length=svc.MAX_NOTE_CHARS)  # null clears it


class ApproveBody(BaseModel):
    """The citizen's explicit approval of these exact facts and note, and their own statement
    that no reply has been received (that sentence is sent to the authority)."""

    review_hash: str = Field(min_length=64, max_length=64)
    confirm: Literal[True]
    no_reply_confirmed: Literal[True]


class EscalationPreviewOut(BaseModel):
    escalation_status: str
    level: int
    recipient: PreviewRecipient | None
    attachments: list[AttachmentOut]
    can_submit: bool
    blockers: list[str]
    send_hash: str | None


class SubmitBody(BaseModel):
    send_hash: str = Field(min_length=64, max_length=64)
    confirm: Literal[True]


def _detail_out(d: svc.EscalationDetail) -> EscalationOut:
    e = d.escalation
    return EscalationOut(
        id=e.id,
        complaint_id=e.complaint_id,
        level=e.level,
        status=e.status,
        note=e.note,
        facts=EscalationFacts(**d.facts) if d.facts else None,
        review_hash=d.review_hash,
        blockers=d.blockers,
        delivery_problem=d.delivery_problem,
        approved_at=e.approved_at,
        created_at=e.created_at,
    )


def _detail(db: Session, user_id: uuid.UUID, escalation_id: uuid.UUID) -> EscalationOut:
    return _detail_out(svc.get_detail(db, user_id=user_id, escalation_id=escalation_id))


def _not_eligible(exc: svc.NotEligible) -> HTTPException:
    return HTTPException(status_code=409, detail={"message": str(exc), "blockers": exc.blockers})


@router.get("/complaints/{complaint_id}/escalation-eligibility", response_model=EligibilityOut)
def escalation_eligibility(complaint_id: uuid.UUID, user_id: UserId, db: Db) -> EligibilityOut:
    """Can this complaint be taken to the next authority now, and if not, why not."""
    try:
        e = svc.eligibility(db, user_id=user_id, complaint_id=complaint_id)
    except NOT_FOUND as exc:
        raise HTTPException(status_code=404, detail="Complaint not found") from exc
    return EligibilityOut(
        can_escalate=e.can_escalate,
        next_level=e.level,
        blockers=e.blockers,
        previous_authority_name=e.previous_authority_name,
        response_days=e.response_days,
        due_at=e.due_at,
        next_authority_name=e.next_authority_name,
        delivery_problem=e.delivery_problem,
        existing_escalation_id=e.existing_escalation_id,
    )


@router.post(
    "/complaints/{complaint_id}/escalations", response_model=EscalationOut, status_code=201
)
def create_escalation(
    complaint_id: uuid.UUID, body: CreateBody, response: Response, user_id: UserId, db: Db
) -> EscalationOut:
    """Start an escalation draft. Sends nothing. Asking again returns the existing one (200)."""
    try:
        esc, created = svc.create_draft(
            db, user_id=user_id, complaint_id=complaint_id, note=body.note
        )
    except NOT_FOUND as exc:
        raise HTTPException(status_code=404, detail="Complaint not found") from exc
    except svc.NotEligible as exc:
        raise _not_eligible(exc) from exc
    except CONFLICT as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if not created:
        response.status_code = 200
    return _detail(db, user_id, esc.id)


@router.get("/complaints/{complaint_id}/escalations", response_model=list[EscalationOut])
def list_escalations(complaint_id: uuid.UUID, user_id: UserId, db: Db) -> list[EscalationOut]:
    try:
        details = svc.list_escalations(db, user_id=user_id, complaint_id=complaint_id)
    except NOT_FOUND as exc:
        raise HTTPException(status_code=404, detail="Complaint not found") from exc
    return [_detail_out(d) for d in details]


@router.get("/escalations/{escalation_id}", response_model=EscalationOut)
def get_escalation(escalation_id: uuid.UUID, user_id: UserId, db: Db) -> EscalationOut:
    try:
        return _detail(db, user_id, escalation_id)
    except NOT_FOUND as exc:
        raise HTTPException(status_code=404, detail="Escalation not found") from exc


@router.patch("/escalations/{escalation_id}", response_model=EscalationOut)
def edit_escalation(
    escalation_id: uuid.UUID, body: NoteBody, user_id: UserId, db: Db
) -> EscalationOut:
    """Change your own note. Only a draft can be edited."""
    try:
        svc.update_note(db, user_id=user_id, escalation_id=escalation_id, note=body.note)
        return _detail(db, user_id, escalation_id)
    except NOT_FOUND as exc:
        raise HTTPException(status_code=404, detail="Escalation not found") from exc
    except CONFLICT as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except svc.NoteTooLong as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/escalations/{escalation_id}/approve", response_model=EscalationOut)
def approve_escalation(
    escalation_id: uuid.UUID, body: ApproveBody, user_id: UserId, db: Db
) -> EscalationOut:
    """Approve exactly what you reviewed. The escalation is then locked until reopened."""
    try:
        svc.approve(
            db,
            user_id=user_id,
            escalation_id=escalation_id,
            review_hash=body.review_hash,
            no_reply_confirmed=body.no_reply_confirmed,
        )
        return _detail(db, user_id, escalation_id)
    except NOT_FOUND as exc:
        raise HTTPException(status_code=404, detail="Escalation not found") from exc
    except svc.NotEligible as exc:
        raise _not_eligible(exc) from exc
    except CONFLICT as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except svc.ConfirmationRequired as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/escalations/{escalation_id}/reopen", response_model=EscalationOut)
def reopen_escalation(escalation_id: uuid.UUID, user_id: UserId, db: Db) -> EscalationOut:
    """Take an approved escalation back to draft to change it. Approve again afterwards."""
    try:
        svc.reopen(db, user_id=user_id, escalation_id=escalation_id)
        return _detail(db, user_id, escalation_id)
    except NOT_FOUND as exc:
        raise HTTPException(status_code=404, detail="Escalation not found") from exc
    except CONFLICT as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("/escalations/{escalation_id}/submission-preview", response_model=EscalationPreviewOut)
def escalation_preview(escalation_id: uuid.UUID, user_id: UserId, db: Db) -> EscalationPreviewOut:
    """Who the escalation would go to, what goes with it, and what blocks sending."""
    try:
        p = svc.preview(db, user_id=user_id, escalation_id=escalation_id)
    except NOT_FOUND as exc:
        raise HTTPException(status_code=404, detail="Escalation not found") from exc
    return EscalationPreviewOut(
        escalation_status=p.escalation.status,
        level=p.escalation.level,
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
    "/escalations/{escalation_id}/submissions",
    response_model=SubmissionOut,
    status_code=201,
    dependencies=[Depends(require_sending_enabled)],
)
def submit_escalation(
    escalation_id: uuid.UUID,
    body: SubmitBody,
    idempotency_key: Annotated[str, Header()],
    response: Response,
    user_id: UserId,
    db: Db,
    sender: Sender,
    storage: Storage,
) -> SubmissionOut:
    """Send the approved escalation, once. The same `Idempotency-Key` never sends twice."""
    try:
        result = svc.submit(
            db,
            sender,
            storage,
            user_id=user_id,
            escalation_id=escalation_id,
            idempotency_key=idempotency_key,
            send_hash=body.send_hash,
        )
    except NOT_FOUND as exc:
        raise HTTPException(status_code=404, detail="Escalation not found") from exc
    except (sub.InvalidIdempotencyKey, sub.IdempotencyKeyReused) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except svc.NotEligible as exc:
        raise _not_eligible(exc) from exc
    except CONFLICT as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except sub.NotReady as exc:
        raise HTTPException(
            status_code=422, detail={"message": str(exc), "missing": exc.missing}
        ) from exc
    except sub.RateLimited as exc:
        raise HTTPException(
            status_code=429, detail=str(exc), headers={"Retry-After": str(exc.retry_after)}
        ) from exc
    except RecipientUnavailable as exc:
        # A setup problem, not the citizen's: nothing is guessed and nothing is sent.
        raise HTTPException(
            status_code=503, detail="Escalating to this authority is not available yet"
        ) from exc
    except sub.SubmissionFailed as exc:
        raise HTTPException(
            status_code=502,
            detail={
                "message": "The escalation could not be sent. You can try again.",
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
    views = sub.list_submissions(db, user_id=user_id, complaint_id=result.submission.complaint_id)
    return _submission_out(next(v for v in views if v.submission.id == result.submission.id))
