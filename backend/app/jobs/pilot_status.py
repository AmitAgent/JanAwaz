"""What needs a person's attention during the pilot. Counts only: no names, contacts or text.

    python -m app.jobs.pilot_status

Exit code 0 means nothing is waiting, 1 means something needs a person, so cron can alert on it.
It only reads; it changes and sends nothing.
"""

from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import get_session_factory
from app.models import Complaint, EvidenceException, Reminder, Submission, User
from app.services.recipients import load_recipients
from app.services.rules import load_rules

STUCK_AFTER = timedelta(minutes=10)
FAILED_WINDOW = timedelta(hours=24)


def attention_counts(db: Session, now: datetime | None = None) -> dict[str, int]:
    """Things a person should look at. All zeros means all clear."""
    now = now or datetime.now(UTC)

    def count(model, *where) -> int:
        return db.scalar(select(func.count()).select_from(model).where(*where))

    return {
        "sends stuck as pending": count(
            Submission, Submission.status == "pending", Submission.created_at < now - STUCK_AFTER
        ),
        "sends failed in the last 24 hours": count(
            Submission, Submission.status == "failed", Submission.created_at >= now - FAILED_WINDOW
        ),
        "reminder emails stuck or failed": count(
            Reminder,
            (Reminder.email_status == "failed")
            | ((Reminder.email_status == "pending") & (Reminder.created_at < now - STUCK_AFTER)),
        ),
        "video exception requests waiting": count(
            EvidenceException, EvidenceException.status == "pending_review"
        ),
    }


def totals(db: Session) -> dict[str, int]:
    def count(model, *where) -> int:
        return db.scalar(select(func.count()).select_from(model).where(*where))

    return {
        "accounts": count(User),
        "drafts": count(Complaint, Complaint.status == "draft"),
        "approved, not sent": count(Complaint, Complaint.status == "approved"),
        "submitted": count(Complaint, Complaint.status == "submitted"),
    }


def main() -> int:
    settings = get_settings()
    with get_session_factory()() as db:
        waiting = attention_counts(db)
        overall = totals(db)
    print(f"sending: {'ON' if settings.sending_enabled else 'PAUSED'}")
    print(f"invite list: {len(settings.invited_contacts) or 'off'}")
    print(f"verified recipients: {len(load_recipients())}")
    print(f"verified rules: {len(load_rules())}")
    for label, value in overall.items():
        print(f"{label}: {value}")
    print("\nneeds attention:")
    for label, value in waiting.items():
        print(f"  {label}: {value}")
    return 1 if any(waiting.values()) else 0


if __name__ == "__main__":
    raise SystemExit(main())
