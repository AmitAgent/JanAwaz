"""Send overdue-response reminders to citizens (Phase 7). Run by hand or from cron:

    python -m app.jobs.send_reminders --dry-run     # list what would be reminded, change nothing
    python -m app.jobs.send_reminders               # create the reminders and email the citizens

Prints counts only, never complaint text. Safe to run as often as you like: a complaint is
reminded once. Without a working email sender the in-app reminders are still created (the email
copy is marked skipped).
"""

import argparse

from fastapi import HTTPException

from app.api.deps import get_email_sender
from app.db.session import get_session_factory
from app.services.reminders import send_due_reminders


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dry-run", action="store_true", help="change and send nothing")
    args = parser.parse_args(argv)

    try:
        sender = get_email_sender()
    except HTTPException:
        sender = None  # fail closed: no email copy, the in-app reminders still work
        print("Email sender is not available: reminders will have no email copy.")

    with get_session_factory()() as db:
        run = send_due_reminders(db, sender, dry_run=args.dry_run)

    label = "DRY RUN (nothing written or sent)" if args.dry_run else "Done"
    print(label)
    for name in (
        "considered",
        "no_rule",
        "not_due",
        "replied",
        "already_reminded",
        "created",
        "email_sent",
        "email_failed",
        "email_skipped",
    ):
        print(f"  {name}: {getattr(run, name)}")
    if args.dry_run:
        print(f"  would_remind: {len(run.would_remind)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
