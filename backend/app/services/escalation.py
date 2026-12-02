"""Escalation to the next verified authority (Phase 7, slice 3).

The rule: JanAwaz never contacts an authority on its own. An escalation is a message the citizen
asks for, reviews, approves and confirms, through the same steps as the first complaint:

1. `create_draft()`: only when the previous level's verified response time has passed, the citizen
   has not recorded a reply, and a verified rule AND a verified recipient exist for the next level.
   Nothing is guessed: with no rule, no recipient or a gap in the levels, there is no escalation.
2. `review facts` (`get_detail()`): who did not answer, for how many days, counted from when, which
   verified rule says so, and who the next authority is. All of it is covered by a `review_hash`.
3. `approve()`: only with that same hash, an explicit confirmation, and the citizen's own statement
   that no reply has been received (that sentence goes to the authority, so it must be theirs).
   A copy of exactly what was approved is kept (`approved_facts`).
4. `preview()` and `submit()`: same as Phase 6. The citizen confirms a `send_hash` (approved
   content, recipient and attachments); everything is re-checked at send time; a `pending` row is
   committed BEFORE sending; the same Idempotency-Key never sends twice; one live submission per
   complaint and level (database rule).

`sent` still means only that the email provider accepted the message. AI never calls any of this.
"""

import hashlib
import json
import secrets
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import Complaint, Connection, Escalation, Submission, SubmissionEvent
from app.services import approval
from app.services import submission as sub
from app.services.audit import record_audit_event
from app.services.email_sender import EmailDeliveryError, EmailSender, OutgoingEmail
from app.services.recipients import Recipient, RecipientUnavailable, resolve_recipient_by_id
from app.services.rules import Rule, escalation_chain
from app.services.storage import MediaStorage

HASH_VERSION = 1
MAX_NOTE_CHARS = 1000
# Reasons that make an escalation unjustified or impossible right now (all become HTTP 409).
ELIGIBILITY_BLOCKERS = ("no_verified_rule", "no_next_authority", "not_due", "reply_recorded")


class EscalationError(Exception):
    """Base class for escalation problems the API maps to HTTP errors."""


class EscalationNotFound(EscalationError):
    """No such escalation for this user (also used for other users': no leaking)."""


class NotSubmitted(EscalationError):
    """Nothing has been sent for this complaint yet, so there is nothing to escalate."""


class NotEligible(EscalationError):
    """The escalation is not allowed now. `blockers` lists machine-readable reasons."""

    def __init__(self, blockers: list[str]):
        super().__init__("This complaint cannot be escalated right now")
        self.blockers = blockers


class NotADraft(EscalationError):
    """Only a draft escalation can be edited or approved."""


class NotApproved(EscalationError):
    """Only an approved escalation can be reopened or sent."""


class ReviewChanged(EscalationError):
    """The facts or the note changed after the citizen reviewed the escalation."""


class ConfirmationRequired(EscalationError):
    """The citizen did not confirm that no reply has been received."""


class NoteTooLong(EscalationError):
    pass


@dataclass
class _Check:
    """What the verified rules, the citizen's own reports and the recipients file say right now."""

    level: int
    blockers: list[str] = field(default_factory=list)
    prev_rule: Rule | None = None
    target_rule: Rule | None = None
    recipient: Recipient | None = None
    due_at: datetime | None = None
    delivery_problem: bool = False


@dataclass
class Eligibility:
    can_escalate: bool
    level: int | None
    blockers: list[str]
    previous_authority_name: str | None = None
    response_days: int | None = None
    due_at: datetime | None = None
    next_authority_name: str | None = None
    delivery_problem: bool = False
    existing_escalation_id: uuid.UUID | None = None


@dataclass
class EscalationDetail:
    escalation: Escalation
    previous_reference: str
    facts: (
        dict | None
    )  # live while draft/approved (None if it cannot be built), approved copy once sent
    review_hash: str | None
    blockers: list[str]
    delivery_problem: bool = False


@dataclass
class EscalationPreview:
    escalation: Escalation
    recipient: Recipient | None
    manifest: list[dict]
    send_hash: str | None
    blockers: list[str]

    @property
    def can_submit(self) -> bool:
        return not self.blockers


@dataclass
class _State:
    escalation: Escalation
    complaint: Complaint
    from_submission: Submission
    check: _Check | None
    facts: dict | None
    review_hash: str | None
    blockers: list[str]


# ---------- helpers ----------


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


def _iso(value: datetime) -> str:
    return _aware(value).astimezone(UTC).isoformat()


def _clean_note(note: str | None) -> str | None:
    cleaned = (note or "").strip()
    if len(cleaned) > MAX_NOTE_CHARS:
        raise NoteTooLong(f"The note can be at most {MAX_NOTE_CHARS} characters")
    return cleaned or None


def _own_escalation(
    db: Session, *, user_id: uuid.UUID, escalation_id: uuid.UUID, lock: bool = False
) -> tuple[Escalation, Complaint]:
    esc = db.scalar(
        select(Escalation).where(Escalation.id == escalation_id, Escalation.user_id == user_id)
    )
    if esc is None:
        raise EscalationNotFound("Escalation not found")
    # The complaint row is the serialization point (as in Phase 6): take its lock first, then
    # re-read the escalation, so a concurrent request cannot act on a stale copy.
    complaint = sub._own_complaint(db, user_id=user_id, complaint_id=esc.complaint_id, lock=lock)
    if lock:
        db.refresh(esc)
    return esc, complaint


def _check(db: Session, complaint: Complaint, from_sub: Submission, now: datetime) -> _Check:
    """Is escalating from this sent submission justified and possible? Read-only.

    The verified chain must reach the level that was sent AND the next one: a level is never
    skipped, and a missing rule is never replaced by a guess.
    """
    check = _Check(level=from_sub.level + 1)
    connection = db.get(Connection, complaint.connection_id) if complaint.connection_id else None
    if connection is None or not complaint.category:
        check.blockers.append("no_verified_rule")
        return check
    chain = escalation_chain(discom=connection.discom, category=complaint.category)
    if len(chain) < from_sub.level:
        check.blockers.append("no_verified_rule")
        return check
    check.prev_rule = chain[from_sub.level - 1]
    if len(chain) < check.level:
        check.blockers.append("no_next_authority")
    else:
        check.target_rule = chain[check.level - 1]
    # The clock of the level that was sent runs from when the provider accepted that message.
    check.due_at = check.prev_rule.due_at(_aware(from_sub.sent_at))
    if now < check.due_at:
        check.blockers.append("not_due")
    kinds = set(
        db.scalars(select(SubmissionEvent.kind).where(SubmissionEvent.submission_id == from_sub.id))
    )
    if "official_reply" in kinds:
        # The message would say "no reply": the citizen's own report says otherwise.
        check.blockers.append("reply_recorded")
    check.delivery_problem = "bounced" in kinds
    if check.target_rule is not None:
        try:
            check.recipient = resolve_recipient_by_id(
                check.target_rule.recipient_id,
                discom=connection.discom,
                category=complaint.category,
                level=check.level,
            )
        except RecipientUnavailable:
            check.blockers.append("no_verified_recipient")
    return check


def _facts(from_sub: Submission, check: _Check) -> dict:
    prev, target = check.prev_rule, check.target_rule
    assert prev is not None and target is not None and check.due_at is not None
    return {
        "level": check.level,
        "previous_reference": from_sub.reference,
        "previous_sent_at": _iso(from_sub.sent_at),
        "previous_authority_name": prev.authority_name,
        "previous_response_days": prev.response_days,
        "previous_due_at": _iso(check.due_at),
        "previous_rule_id": prev.id,
        "previous_source_url": prev.official_source_url,
        "previous_verified_on": prev.verified_on.isoformat(),
        "next_rule_id": target.id,
        "next_authority_name": target.authority_name,
    }


def _review_hash(esc: Escalation, complaint: Complaint, facts: dict) -> str:
    """A fingerprint of everything the citizen approves in the escalation."""
    payload = {
        "v": HASH_VERSION,
        "escalation_id": str(esc.id),
        "complaint_id": str(complaint.id),
        "complaint_approved_hash": complaint.approved_hash,
        "from_submission_id": str(esc.from_submission_id),
        "note": esc.note,
        "facts": facts,
    }
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _send_hash(esc: Escalation, recipient: Recipient, manifest: list[dict]) -> str:
    payload = {
        "v": HASH_VERSION,
        "escalation_id": str(esc.id),
        "level": esc.level,
        "approved_hash": esc.approved_hash,
        "recipient_id": recipient.id,
        "recipient_email": recipient.email,
        "manifest": manifest,
    }
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _state(db: Session, esc: Escalation, complaint: Complaint, now: datetime) -> _State:
    from_sub = db.get(Submission, esc.from_submission_id)
    if esc.status == "submitted":  # history: show what was approved, never today's rules
        return _State(
            esc, complaint, from_sub, None, esc.approved_facts, esc.approved_hash,
            ["already_submitted"],
        )  # fmt: skip
    check = _check(db, complaint, from_sub, now)
    facts = review_hash = None
    if check.prev_rule is not None and check.target_rule is not None:
        facts = _facts(from_sub, check)
        review_hash = _review_hash(esc, complaint, facts)
    return _State(esc, complaint, from_sub, check, facts, review_hash, list(check.blockers))


def _now(now: datetime | None) -> datetime:
    return _aware(now or datetime.now(UTC))


# ---------- before the draft ----------


def eligibility(
    db: Session, *, user_id: uuid.UUID, complaint_id: uuid.UUID, now: datetime | None = None
) -> Eligibility:
    """Can this complaint be escalated now, and if not, why not. Read-only."""
    complaint = sub._own_complaint(db, user_id=user_id, complaint_id=complaint_id)
    from_sub = sub.latest_sent(db, complaint.id)
    if from_sub is None:
        return Eligibility(False, None, ["not_submitted"])
    check = _check(db, complaint, from_sub, _now(now))
    existing = db.scalar(
        select(Escalation.id).where(
            Escalation.complaint_id == complaint.id, Escalation.level == check.level
        )
    )
    return Eligibility(
        can_escalate=not check.blockers,
        level=check.level,
        blockers=check.blockers,
        previous_authority_name=check.prev_rule.authority_name if check.prev_rule else None,
        response_days=check.prev_rule.response_days if check.prev_rule else None,
        due_at=check.due_at,
        next_authority_name=check.target_rule.authority_name if check.target_rule else None,
        delivery_problem=check.delivery_problem,
        existing_escalation_id=existing,
    )


def create_draft(
    db: Session,
    *,
    user_id: uuid.UUID,
    complaint_id: uuid.UUID,
    note: str | None = None,
    now: datetime | None = None,
) -> tuple[Escalation, bool]:
    """Start an escalation to the next level. Returns (escalation, created).

    Asking again for the same level returns the existing one (created=False): there is one
    escalation per complaint and level.
    """
    complaint = sub._own_complaint(db, user_id=user_id, complaint_id=complaint_id, lock=True)
    from_sub = sub.latest_sent(db, complaint.id)
    if from_sub is None:
        raise NotSubmitted("Nothing has been sent for this complaint yet")
    level = from_sub.level + 1
    existing = db.scalar(
        select(Escalation).where(Escalation.complaint_id == complaint.id, Escalation.level == level)
    )
    if existing is not None:
        return existing, False
    check = _check(db, complaint, from_sub, _now(now))
    if check.blockers:
        raise NotEligible(check.blockers)
    esc = Escalation(
        id=uuid.uuid4(),
        complaint_id=complaint.id,
        user_id=user_id,
        level=level,
        from_submission_id=from_sub.id,
        note=_clean_note(note),
        status="draft",
    )
    db.add(esc)
    record_audit_event(
        db,
        action="escalation.created",
        entity_type="escalation",
        entity_id=esc.id,
        actor_user_id=user_id,
        metadata={"complaint_id": str(complaint.id), "level": level},  # no text
    )
    try:
        db.commit()
    except IntegrityError:  # a parallel request created it first
        db.rollback()
        again = db.scalar(
            select(Escalation).where(
                Escalation.complaint_id == complaint_id, Escalation.level == level
            )
        )
        if again is None:
            raise
        return again, False
    return esc, True


# ---------- review, edit, approve, reopen ----------


def get_detail(
    db: Session, *, user_id: uuid.UUID, escalation_id: uuid.UUID, now: datetime | None = None
) -> EscalationDetail:
    """The facts the citizen reviews and the `review_hash` to send back. Read-only."""
    esc, complaint = _own_escalation(db, user_id=user_id, escalation_id=escalation_id)
    state = _state(db, esc, complaint, _now(now))
    return EscalationDetail(
        escalation=esc,
        previous_reference=state.from_submission.reference,
        facts=state.facts,
        review_hash=state.review_hash,
        blockers=state.blockers,
        delivery_problem=bool(state.check and state.check.delivery_problem),
    )


def list_escalations(
    db: Session, *, user_id: uuid.UUID, complaint_id: uuid.UUID, now: datetime | None = None
) -> list[EscalationDetail]:
    sub._own_complaint(db, user_id=user_id, complaint_id=complaint_id)
    ids = list(
        db.scalars(
            select(Escalation.id)
            .where(Escalation.complaint_id == complaint_id)
            .order_by(Escalation.level)
        )
    )
    return [get_detail(db, user_id=user_id, escalation_id=i, now=now) for i in ids]


def update_note(
    db: Session, *, user_id: uuid.UUID, escalation_id: uuid.UUID, note: str | None
) -> Escalation:
    """Change the citizen's own note. Only while the escalation is a draft."""
    esc, _ = _own_escalation(db, user_id=user_id, escalation_id=escalation_id, lock=True)
    if esc.status != "draft":
        raise NotADraft("Only a draft escalation can be edited")
    esc.note = _clean_note(note)
    record_audit_event(
        db,
        action="escalation.edited",
        entity_type="escalation",
        entity_id=esc.id,
        actor_user_id=user_id,
    )  # the note text is never put in the audit log
    db.commit()
    return esc


def approve(
    db: Session,
    *,
    user_id: uuid.UUID,
    escalation_id: uuid.UUID,
    review_hash: str,
    no_reply_confirmed: bool,
    now: datetime | None = None,
) -> Escalation:
    """Record the citizen's explicit approval of exactly the facts and note they reviewed."""
    if no_reply_confirmed is not True:
        raise ConfirmationRequired("Please confirm that you have not received a reply")
    esc, complaint = _own_escalation(db, user_id=user_id, escalation_id=escalation_id, lock=True)
    if esc.status != "draft":
        raise NotADraft("Only a draft escalation can be approved")
    state = _state(db, esc, complaint, _now(now))
    if state.blockers:
        raise NotEligible(state.blockers)
    if review_hash != state.review_hash:
        raise ReviewChanged(
            "This escalation changed after you reviewed it. Please review it again."
        )
    esc.status = "approved"
    esc.approved_at = datetime.now(UTC)
    esc.approved_hash = state.review_hash
    esc.approved_facts = state.facts
    record_audit_event(
        db,
        action="escalation.approved",
        entity_type="escalation",
        entity_id=esc.id,
        actor_user_id=user_id,
        metadata={
            "review_hash": state.review_hash,
            "level": esc.level,
            "no_reply_confirmed": True,
        },  # hash and flags only, never the note or the complaint text
    )
    db.commit()
    return esc


def reopen(db: Session, *, user_id: uuid.UUID, escalation_id: uuid.UUID) -> Escalation:
    """Take an approved escalation back to draft. Approval has to be given again."""
    esc, _ = _own_escalation(db, user_id=user_id, escalation_id=escalation_id, lock=True)
    if esc.status != "approved":
        raise NotApproved("Only an approved escalation can be reopened")
    if db.scalar(
        select(Submission.id).where(
            Submission.complaint_id == esc.complaint_id,
            Submission.level == esc.level,
            Submission.status == "pending",
        )
    ):
        raise sub.SubmissionInProgress("A submission for this escalation is in progress")
    esc.status = "draft"
    esc.approved_at = None
    esc.approved_hash = None
    esc.approved_facts = None
    record_audit_event(
        db,
        action="escalation.reopened",
        entity_type="escalation",
        entity_id=esc.id,
        actor_user_id=user_id,
    )
    db.commit()
    return esc


# ---------- preview and send ----------


def _inspect_send(
    db: Session, esc: Escalation, complaint: Complaint, now: datetime
) -> EscalationPreview:
    state = _state(db, esc, complaint, now)
    blockers: list[str] = []
    if esc.status == "submitted":
        blockers.append("already_submitted")
    else:
        if esc.status != "approved":
            blockers.append("not_approved")
        blockers.extend(state.blockers)
    review = approval.review(db, user_id=complaint.user_id, complaint_id=complaint.id)
    blockers.extend(review.missing)
    if esc.status == "approved" and (
        state.review_hash is None
        or state.review_hash != esc.approved_hash
        or review.review_hash != complaint.approved_hash
    ):
        blockers.append("approval_outdated")
    manifest = sub._plan_attachments(review.media, get_settings().email_max_attachment_bytes)
    recipient = state.check.recipient if state.check else None
    send_hash = None
    if recipient is not None and esc.approved_hash:
        send_hash = _send_hash(esc, recipient, manifest)
    live = db.scalar(
        select(Submission.id).where(
            Submission.complaint_id == esc.complaint_id,
            Submission.level == esc.level,
            Submission.status.in_(("pending", "sent")),
        )
    )
    if live and "already_submitted" not in blockers:
        blockers.append("submission_in_progress")
    return EscalationPreview(esc, recipient, manifest, send_hash, blockers)


def preview(
    db: Session, *, user_id: uuid.UUID, escalation_id: uuid.UUID, now: datetime | None = None
) -> EscalationPreview:
    """Who the escalation would go to, what goes with it, and what blocks it. Read-only."""
    esc, complaint = _own_escalation(db, user_id=user_id, escalation_id=escalation_id)
    return _inspect_send(db, esc, complaint, _now(now))


def _local_date(value: str) -> str:
    return datetime.fromisoformat(value).strftime("%Y-%m-%d")


def _build_email(
    *,
    submission: Submission,
    esc: Escalation,
    complaint: Complaint,
    facts: dict,
    connection_discom: str,
    ca_number: str,
    manifest: list[dict],
    attachments: tuple,
) -> OutgoingEmail:
    title = " ".join((complaint.title or "").split())  # no line breaks in a header
    attach_names = iter(a.filename for a in attachments)
    lines = []
    for item in manifest:
        size_mb = item["size_bytes"] / (1024 * 1024)
        where = f"attached as {next(attach_names)}" if item["attached"] else "not attached"
        lines.append(f"- {item['kind']}, {size_mb:.1f} MB, SHA-256 {item['sha256']} ({where})")
    evidence = "\n".join(lines) or "- none"
    approved = esc.approved_at.strftime("%Y-%m-%d %H:%M UTC") if esc.approved_at else ""
    first_sent = _local_date(facts["previous_sent_at"])
    due = _local_date(facts["previous_due_at"])
    source = facts["previous_source_url"] or "not given"
    note = f"\nNote from the consumer:\n{esc.note}\n" if esc.note else ""
    body = f"""JanAwaz escalation reference: {submission.reference}
Earlier complaint reference: {facts["previous_reference"]}

This is an ESCALATION (level {facts["level"]}) of a complaint that was first sent to
{facts["previous_authority_name"]} on {first_sent}. {facts["previous_authority_name"]} has
{facts["previous_response_days"]} days to respond (source: {source}, checked on
{facts["previous_verified_on"]}). That period ended on {due}. The consumer states that no reply has
been received. It is now sent to {facts["next_authority_name"]}.

यह शिकायत पहले {facts["previous_reference"]} संदर्भ से {facts["previous_authority_name"]} को
{first_sent} को भेजी गई थी। जवाब देने की समय-सीमा {facts["previous_response_days"]} दिन थी, जो {due}
को पूरी हो गई। उपभोक्ता के अनुसार अब तक कोई जवाब नहीं मिला है, इसलिए इसे अगले स्तर
({facts["next_authority_name"]}) को भेजा जा रहा है।

This complaint was written and approved by the consumer, and is forwarded by JanAwaz, an independent
citizen-assistance platform. JanAwaz is not part of any government body or electricity company.

यह शिकायत उपभोक्ता ने स्वयं तैयार कर स्वीकृत की है और जनआवाज़ (एक स्वतंत्र नागरिक सहायता मंच) के
माध्यम से भेजी गई है। जनआवाज़ किसी सरकारी विभाग या बिजली कंपनी का हिस्सा नहीं है।
{note}
DISCOM: {connection_discom}
CA Number: {ca_number}
Category: {complaint.category}
Title: {title}

Complaint:
{complaint.description}

Evidence on file (SHA-256 is shown so the files can be matched later):
{evidence}

Escalation approved by the consumer on: {approved}
Please quote {submission.reference} (and {facts["previous_reference"]}) in any reply.
"""
    return OutgoingEmail(
        message_id=f"<{submission.id}@janawaz>",
        to=submission.recipient_email,
        subject=f"[JanAwaz {submission.reference}] Escalation (level {facts['level']}): {title}"[
            :200
        ],
        text_body=body,
        reply_to=get_settings().email_reply_to or None,
        attachments=attachments,
    )


def submit(
    db: Session,
    sender: EmailSender,
    storage: MediaStorage,
    *,
    user_id: uuid.UUID,
    escalation_id: uuid.UUID,
    idempotency_key: str,
    send_hash: str,
    now: datetime | None = None,
) -> sub.SubmitResult:
    """Send the approved escalation once. Safe to call again with the same key."""
    if not sub.KEY_RE.match(idempotency_key or ""):
        raise sub.InvalidIdempotencyKey("Idempotency-Key must be 8-128 letters, digits or . _ : -")
    esc, complaint = _own_escalation(db, user_id=user_id, escalation_id=escalation_id, lock=True)

    existing = db.scalar(
        select(Submission).where(
            Submission.complaint_id == complaint.id, Submission.idempotency_key == idempotency_key
        )
    )
    if existing is not None:
        if existing.escalation_id != esc.id or existing.send_hash != send_hash:
            raise sub.IdempotencyKeyReused(
                "This Idempotency-Key was used for a different confirmation"
            )
        return sub.SubmitResult(existing, replayed=True)

    if esc.status == "submitted":
        raise sub.AlreadySubmitted("This escalation has already been sent")
    if esc.status != "approved":
        raise NotApproved("Only an approved escalation can be sent")
    if sub._recent_attempts(db, user_id) >= get_settings().submission_max_per_hour:
        raise sub.RateLimited()

    current = _inspect_send(db, esc, complaint, _now(now))
    missing = [
        b
        for b in current.blockers
        if b in ("connection", "category", "title", "description", "evidence")
    ]
    if missing:
        raise sub.NotReady(missing)
    not_eligible = [b for b in current.blockers if b in ELIGIBILITY_BLOCKERS]
    if not_eligible:
        raise NotEligible(not_eligible)
    if "approval_outdated" in current.blockers:
        raise sub.ApprovalOutdated("The escalation no longer matches what was approved")
    if "no_verified_recipient" in current.blockers or current.recipient is None:
        raise RecipientUnavailable("No verified recipient is available for this level")
    if "submission_in_progress" in current.blockers:
        raise sub.SubmissionInProgress("A submission for this escalation is already in progress")
    if current.send_hash != send_hash:
        raise sub.SendChanged("The recipient or contents changed. Please review them again.")

    review = approval.review(db, user_id=user_id, complaint_id=complaint.id)
    recipient = current.recipient
    submission = Submission(
        complaint_id=complaint.id,
        user_id=user_id,
        level=esc.level,
        escalation_id=esc.id,
        idempotency_key=idempotency_key,
        status="pending",
        reference="JA-" + secrets.token_hex(6).upper(),
        approved_hash=esc.approved_hash,
        send_hash=send_hash,
        recipient_id=recipient.id,
        recipient_name=recipient.name,
        recipient_email=recipient.email,
        recipient_source_url=recipient.official_source_url,
        recipient_verified_on=recipient.verified_on,
        attachment_manifest=current.manifest,
    )
    try:
        db.add(submission)
        db.flush()
        record_audit_event(
            db,
            action="submission.attempted",
            entity_type="submission",
            entity_id=submission.id,
            actor_user_id=user_id,
            metadata={
                "complaint_id": str(complaint.id),
                "escalation_id": str(esc.id),
                "level": esc.level,
                "reference": submission.reference,
                "recipient_id": recipient.id,
            },
        )
        db.commit()  # the attempt is on record BEFORE anything leaves the system
    except IntegrityError as exc:  # lost a race: someone else's attempt is live
        db.rollback()
        raise sub.SubmissionInProgress(
            "A submission for this escalation is already in progress"
        ) from exc

    attachments = sub._read_attachments(storage, review.media, current.manifest)
    message = _build_email(
        submission=submission,
        esc=esc,
        complaint=complaint,
        facts=esc.approved_facts,  # == the live facts: the hash check above proved it
        connection_discom=review.connection.discom,
        ca_number=review.connection.ca_number_normalized,
        manifest=current.manifest,
        attachments=attachments,
    )
    try:
        result = sender.send(message)
    except EmailDeliveryError as exc:
        sub._mark_failed(db, submission, user_id, exc.code)
        raise sub.SubmissionFailed(submission) from exc
    except Exception as exc:  # never leave a pending row behind for a failure we saw
        sub._mark_failed(db, submission, user_id, "unexpected_error")
        raise sub.SubmissionFailed(submission) from exc

    submission.status = "sent"
    submission.provider = result.provider
    submission.provider_message_id = result.provider_message_id
    submission.sent_at = datetime.now(UTC)
    esc.status = "submitted"
    record_audit_event(
        db,
        action="submission.sent",
        entity_type="submission",
        entity_id=submission.id,
        actor_user_id=user_id,
        metadata={
            "complaint_id": str(complaint.id),
            "escalation_id": str(esc.id),
            "level": esc.level,
            "provider": result.provider,
        },
    )
    db.commit()
    return sub.SubmitResult(submission, replayed=False)
