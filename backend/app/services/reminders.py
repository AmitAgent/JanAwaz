"""Reminders that a verified response time has passed (Phase 7, slice 2).

A reminder is a notice to the CITIZEN. It never contacts an authority and starts no escalation
(that is slice 3, behind the same preview and approval as Phase 6).

When a complaint is reminded:
- it was submitted and its live submission was accepted by the email provider (`sent`),
- there is exactly one verified level-1 rule for its DISCOM and category (no rule, no reminder),
- the rule's days, counted from the submission's `sent_at`, have passed,
- the citizen has not recorded an `official_reply`, and
- it has not been reminded for this level before (database rule).
"""

import logging
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import (
    Complaint,
    Connection,
    ContactMethod,
    Reminder,
    Submission,
    SubmissionEvent,
)
from app.services.audit import record_audit_event
from app.services.email_sender import EmailDeliveryError, EmailSender, OutgoingEmail
from app.services.rules import Rule, RuleUnavailable, resolve_rule

logger = logging.getLogger("janawaz.reminders")

REMINDER_LEVEL = 1  # only the first authority has a reminder until escalation exists


class ComplaintNotFound(Exception):
    pass


@dataclass
class ReminderRun:
    """Counts only (never complaint text), so a run can be printed and logged safely."""

    considered: int = 0
    no_rule: int = 0
    not_due: int = 0
    replied: int = 0
    already_reminded: int = 0
    created: int = 0
    email_sent: int = 0
    email_failed: int = 0
    email_skipped: int = 0
    would_remind: list[uuid.UUID] = field(default_factory=list)  # dry run only


@dataclass(frozen=True)
class ReminderView:
    reminder: Reminder
    reference: str


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


def _citizen_email(db: Session, user_id: uuid.UUID) -> str | None:
    """The citizen's own verified email, if any. A mobile number alone gets the in-app notice."""
    contact = db.scalar(
        select(ContactMethod)
        .where(
            ContactMethod.user_id == user_id,
            ContactMethod.kind == "email",
            ContactMethod.is_verified.is_(True),
        )
        .order_by(ContactMethod.created_at)
    )
    return contact.value if contact else None


def _build_email(reminder: Reminder, reference: str, to: str) -> OutgoingEmail:
    due = _aware(reminder.due_at).strftime("%Y-%m-%d")
    source = reminder.rule_source_url or "not given"
    checked = reminder.rule_verified_on.isoformat() if reminder.rule_verified_on else "not given"
    body = f"""JanAwaz reminder for your complaint {reference}

The response time for your complaint has passed. {reminder.authority_name} has
{reminder.response_days} days to respond, counted from the day your complaint was sent. That period
ended on {due}.

Where this time limit comes from: {source} (checked on {checked}).

This is only a reminder. JanAwaz has not contacted anyone about this, and will not send anything
without your approval. If you have already received a reply, you can record it in JanAwaz.

आपकी शिकायत {reference} पर जवाब देने की समय-सीमा बीत चुकी है। {reminder.authority_name} को शिकायत
भेजे जाने के दिन से {reminder.response_days} दिनों में जवाब देना था, जो {due} को पूरे हो गए।

यह केवल एक याद दिलाने वाला संदेश है। जनआवाज़ ने इस बारे में किसी से संपर्क नहीं किया है और आपकी
स्वीकृति के बिना कुछ नहीं भेजेगा।
"""
    return OutgoingEmail(
        message_id=f"<reminder-{reminder.id}@janawaz>",
        to=to,
        subject=f"[JanAwaz {reference}] The response time for your complaint has passed",
        text_body=body,
        reply_to=get_settings().email_reply_to or None,
    )


def _candidates(db: Session) -> list[tuple[Complaint, Submission]]:
    rows = db.execute(
        select(Complaint, Submission)
        .join(Submission, Submission.complaint_id == Complaint.id)
        .where(
            Complaint.status == "submitted",
            Submission.status == "sent",
            Submission.level == REMINDER_LEVEL,  # an escalation's clock is not a reminder's
        )
        .order_by(Submission.sent_at)
    ).all()
    return [(c, s) for c, s in rows]


def _email_reminder(
    db: Session,
    sender: EmailSender | None,
    reminder: Reminder,
    reference: str,
    run: ReminderRun,
) -> None:
    """Try the optional email copy once. The reminder row already exists and stays either way."""
    address = _citizen_email(db, reminder.user_id)
    if sender is None:
        reminder.email_status, reminder.error_code = "skipped", "email_unavailable"
        run.email_skipped += 1
    elif address is None:
        reminder.email_status, reminder.error_code = "skipped", "no_verified_email"
        run.email_skipped += 1
    else:
        try:
            result = sender.send(_build_email(reminder, reference, address))
        except EmailDeliveryError:
            reminder.email_status, reminder.error_code = "failed", "email_error"
            run.email_failed += 1
        else:
            reminder.email_status = "sent"
            reminder.provider_message_id = result.provider_message_id
            run.email_sent += 1
    record_audit_event(
        db,
        action=f"reminder.email_{reminder.email_status}",
        entity_type="reminder",
        entity_id=reminder.id,
        metadata={"complaint_id": str(reminder.complaint_id), "error_code": reminder.error_code},
    )
    db.commit()


def send_due_reminders(
    db: Session,
    sender: EmailSender | None,
    *,
    now: datetime | None = None,
    dry_run: bool = False,
) -> ReminderRun:
    """Create (and try to email) a reminder for every complaint whose verified time has passed.

    Safe to run again and again: a complaint is reminded once per level. With `dry_run` nothing is
    written or sent; `would_remind` lists the complaints that would be reminded.
    """
    now = _aware(now or datetime.now(UTC))
    run = ReminderRun()
    for complaint, submission in _candidates(db):
        run.considered += 1
        connection = (
            db.get(Connection, complaint.connection_id) if complaint.connection_id else None
        )
        if connection is None or not complaint.category or submission.sent_at is None:
            run.no_rule += 1
            continue
        try:
            rule: Rule = resolve_rule(
                discom=connection.discom, category=complaint.category, level=REMINDER_LEVEL
            )
        except RuleUnavailable:
            run.no_rule += 1
            continue
        due_at = rule.due_at(_aware(submission.sent_at))
        if now < due_at:
            run.not_due += 1
            continue
        if db.scalar(
            select(Reminder.id).where(
                Reminder.complaint_id == complaint.id, Reminder.level == REMINDER_LEVEL
            )
        ):
            run.already_reminded += 1
            continue
        if db.scalar(
            select(SubmissionEvent.id).where(
                SubmissionEvent.submission_id == submission.id,
                SubmissionEvent.kind == "official_reply",
            )
        ):
            run.replied += 1
            continue
        if dry_run:
            run.would_remind.append(complaint.id)
            continue

        reminder = Reminder(
            id=uuid.uuid4(),
            complaint_id=complaint.id,
            user_id=complaint.user_id,
            submission_id=submission.id,
            level=REMINDER_LEVEL,
            rule_id=rule.id,
            authority_name=rule.authority_name,
            response_days=rule.response_days,
            due_at=due_at,
            rule_source_url=rule.official_source_url,
            rule_verified_on=rule.verified_on,
            email_status="pending",
        )
        db.add(reminder)
        record_audit_event(
            db,
            action="reminder.created",
            entity_type="reminder",
            entity_id=reminder.id,
            metadata={
                "complaint_id": str(complaint.id),
                "level": REMINDER_LEVEL,
                "rule_id": rule.id,
            },  # no complaint text
        )
        try:
            db.commit()  # the notice exists BEFORE any email is tried
        except IntegrityError:
            db.rollback()  # another run reminded this complaint first
            run.already_reminded += 1
            continue
        run.created += 1
        _email_reminder(db, sender, reminder, submission.reference, run)
    return run


def list_reminders(
    db: Session, *, user_id: uuid.UUID, complaint_id: uuid.UUID | None = None
) -> list[ReminderView]:
    """The citizen's own reminders, newest first. Another user's complaint is 'not found'."""
    stmt = (
        select(Reminder, Submission.reference)
        .join(Submission, Submission.id == Reminder.submission_id)
        .where(Reminder.user_id == user_id)
        .order_by(Reminder.created_at.desc())
    )
    if complaint_id is not None:
        owned = db.scalar(
            select(Complaint.id).where(Complaint.id == complaint_id, Complaint.user_id == user_id)
        )
        if owned is None:
            raise ComplaintNotFound("Complaint not found")
        stmt = stmt.where(Reminder.complaint_id == complaint_id)
    return [ReminderView(r, ref) for r, ref in db.execute(stmt).all()]
