"""Review "I cannot record a video" requests. For trusted operators with server access.

    python -m app.jobs.review_exceptions list
    python -m app.jobs.review_exceptions approve <request-id> --reviewer "Your name"
    python -m app.jobs.review_exceptions reject  <request-id> --reviewer "Your name"

`list` shows the citizen's reason, which is private: do not copy it elsewhere.
"""

import argparse
import uuid

from app.db.session import get_session_factory
from app.services import media as svc


def _safe(text: str) -> str:
    """Citizen text must not be able to send control codes to the reviewer's terminal."""
    return "".join(c if c.isprintable() else " " for c in text)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list")
    for name in ("approve", "reject"):
        sub = commands.add_parser(name)
        sub.add_argument("request_id", type=uuid.UUID)
        sub.add_argument("--reviewer", required=True)
    args = parser.parse_args(argv)

    with get_session_factory()() as db:
        if args.command == "list":
            pending = svc.pending_evidence_exceptions(db)
            print(f"{len(pending)} waiting")
            for item in pending:
                print(f"\n{item.id}\n  asked: {item.created_at:%Y-%m-%d %H:%M}")
                print(f"  reason: {_safe(item.reason)}")
            return 0
        try:
            result = svc.decide_evidence_exception(
                db,
                exception_id=args.request_id,
                approve=args.command == "approve",
                reviewer=args.reviewer,
            )
        except svc.MediaError as error:
            print(error)
            return 1
        print(f"Request {result.id} is now {result.status}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
