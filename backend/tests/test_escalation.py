import json
import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.core.config import Settings
from app.models import (
    AuditEvent,
    Complaint,
    Escalation,
    Reminder,
    Submission,
    SubmissionEvent,
    User,
)
from app.services import escalation as svc
from app.services import recipients as recipients_mod
from app.services import reminders as reminders_svc
from app.services import rules as rules_mod
from app.services import submission as submission_svc
from app.services.email_sender import ConsoleEmailSender, EmailDeliveryError
from tests import test_reminders as base

_submitted, _after = base._submitted, base._after
storage = base.storage  # shared fixture: pytest finds it by name in this module

L2_RECIPIENT = {
    **base.RECIPIENT,
    "id": "sbpdcl-appeal",
    "level": 2,
    "name": "SBPDCL Appellate Office",
    "email": "appeal@example.org",
}
L3_RECIPIENT = {
    **base.RECIPIENT,
    "id": "sbpdcl-ombudsman",
    "level": 3,
    "name": "Electricity Ombudsman",
    "email": "ombudsman@example.org",
}
L2_RULE = {
    **base.RULE,
    "id": "sbpdcl-l2",
    "level": 2,
    "authority_name": "SBPDCL Appellate Authority",
    "response_days": 30,
    "recipient_id": "sbpdcl-appeal",
}
L3_RULE = {
    **base.RULE,
    "id": "sbpdcl-l3",
    "level": 3,
    "authority_name": "Electricity Ombudsman",
    "response_days": 45,
    "recipient_id": "sbpdcl-ombudsman",
}


@pytest.fixture
def env(tmp_path, monkeypatch):
    """Level-1 recipient and rule, plus a level-2 office and rule (all verified, in temp files)."""
    rec_path, rule_path = tmp_path / "recipients.json", tmp_path / "rules.json"
    s = Settings(
        recipients_file=str(rec_path),
        rules_file=str(rule_path),
        email_reply_to="replies@janawaz.test",
    )
    for module in (submission_svc, recipients_mod, rules_mod, reminders_svc, svc):
        monkeypatch.setattr(module, "get_settings", lambda: s)

    def use(recipients=(base.RECIPIENT, L2_RECIPIENT), rules=(base.RULE, L2_RULE)):
        rec_path.write_text(json.dumps({"recipients": list(recipients)}))
        rule_path.write_text(json.dumps({"rules": list(rules)}))

    use()
    return SimpleNamespace(use=use)


def _ready(db, storage):
    """A sent complaint whose 15-day level-1 time has passed: (user, complaint, sub, now)."""
    user, complaint, first = _submitted(db, storage)
    return user, complaint, first, _after(first, 20)


def _draft(db, user, complaint, now, note=None):
    esc, created = svc.create_draft(
        db, user_id=user.id, complaint_id=complaint.id, note=note, now=now
    )
    assert created
    return esc


def _approve(db, user, esc, now):
    d = svc.get_detail(db, user_id=user.id, escalation_id=esc.id, now=now)
    return svc.approve(
        db, user_id=user.id, escalation_id=esc.id, review_hash=d.review_hash,
        no_reply_confirmed=True, now=now,
    )  # fmt: skip


def _send(db, storage, user, esc, now, sender=None, key="escalate-key-1"):
    sender = sender or ConsoleEmailSender()
    p = svc.preview(db, user_id=user.id, escalation_id=esc.id, now=now)
    result = svc.submit(
        db, sender, storage, user_id=user.id, escalation_id=esc.id,
        idempotency_key=key, send_hash=p.send_hash, now=now,
    )  # fmt: skip
    return result, sender


def _actions(db):
    return [a.action for a in db.scalars(select(AuditEvent).order_by(AuditEvent.created_at))]


# ---------- eligibility ----------


def test_nothing_sent_means_nothing_to_escalate(db, storage, env):
    user, complaint, _, now = _ready(db, storage)
    other = User()
    db.add(other)
    db.commit()
    with pytest.raises(submission_svc.ComplaintNotFound):
        svc.eligibility(db, user_id=other.id, complaint_id=complaint.id, now=now)
    # an approved but unsent complaint
    complaint.status = "approved"
    for s in db.scalars(select(Submission)):
        s.status = "failed"
    db.commit()
    e = svc.eligibility(db, user_id=user.id, complaint_id=complaint.id, now=now)
    assert not e.can_escalate and e.blockers == ["not_submitted"]
    with pytest.raises(svc.NotSubmitted):
        svc.create_draft(db, user_id=user.id, complaint_id=complaint.id, now=now)


def test_not_due_until_the_verified_time_has_passed(db, storage, env):
    user, complaint, first, _ = _ready(db, storage)
    early = svc.eligibility(db, user_id=user.id, complaint_id=complaint.id, now=_after(first, 14))
    assert early.blockers == ["not_due"] and not early.can_escalate
    assert early.previous_authority_name == "SBPDCL Grievance Cell" and early.response_days == 15
    exactly = svc.eligibility(db, user_id=user.id, complaint_id=complaint.id, now=_after(first, 15))
    assert exactly.can_escalate and exactly.level == 2  # due exactly at the deadline counts
    assert exactly.next_authority_name == "SBPDCL Appellate Authority"
    with pytest.raises(svc.NotEligible) as err:
        svc.create_draft(db, user_id=user.id, complaint_id=complaint.id, now=_after(first, 14))
    assert err.value.blockers == ["not_due"]
    assert db.scalars(select(Escalation)).first() is None


def test_no_rule_for_the_next_level_means_no_escalation(db, storage, env):
    user, complaint, _, now = _ready(db, storage)
    env.use(rules=(base.RULE,))
    e = svc.eligibility(db, user_id=user.id, complaint_id=complaint.id, now=now)
    assert e.blockers == ["no_next_authority"]


def test_a_gap_in_the_levels_ends_the_chain(db, storage, env):
    user, complaint, _, now = _ready(db, storage)
    env.use(rules=(base.RULE, L3_RULE))  # level 2 is missing: level 3 must not be used
    e = svc.eligibility(db, user_id=user.id, complaint_id=complaint.id, now=now)
    assert e.blockers == ["no_next_authority"]


def test_without_the_level_1_rule_there_is_no_chain(db, storage, env):
    user, complaint, _, now = _ready(db, storage)
    env.use(rules=(L2_RULE,))
    e = svc.eligibility(db, user_id=user.id, complaint_id=complaint.id, now=now)
    assert e.blockers == ["no_verified_rule"]


@pytest.mark.parametrize(
    "recipients",
    [
        pytest.param((base.RECIPIENT,), id="rule names a recipient that is not on file"),
        pytest.param(
            (base.RECIPIENT, {**L2_RECIPIENT, "level": 1}), id="recipient is for another level"
        ),
        pytest.param(
            (base.RECIPIENT, {**L2_RECIPIENT, "discom": "NBPDCL"}), id="recipient of another DISCOM"
        ),
        pytest.param(
            (base.RECIPIENT, {**L2_RECIPIENT, "categories": ["billing"]}), id="category not covered"
        ),
    ],
)
def test_no_verified_recipient_means_no_escalation(db, storage, env, recipients):
    user, complaint, _, now = _ready(db, storage)
    env.use(recipients=recipients)
    e = svc.eligibility(db, user_id=user.id, complaint_id=complaint.id, now=now)
    assert e.blockers == ["no_verified_recipient"] and not e.can_escalate


def test_a_rule_without_a_recipient_id_means_no_escalation(db, storage, env):
    user, complaint, _, now = _ready(db, storage)
    no_recipient = {k: v for k, v in L2_RULE.items() if k != "recipient_id"}
    env.use(rules=(base.RULE, no_recipient))
    e = svc.eligibility(db, user_id=user.id, complaint_id=complaint.id, now=now)
    assert e.blockers == ["no_verified_recipient"]


def test_the_escalation_office_is_never_a_first_recipient(db, storage, env):
    # a level-2 office on file for the same DISCOM must not make the FIRST submission ambiguous
    assert (
        recipients_mod.resolve_recipient(discom="SBPDCL", category="no_power").id == "sbpdcl-test"
    )
    assert recipients_mod.resolve_recipient(discom="SBPDCL", category="no_power", level=2).id == (
        "sbpdcl-appeal"
    )


def test_a_recorded_reply_blocks_escalation_but_an_acknowledgement_does_not(db, storage, env):
    user, complaint, _, now = _ready(db, storage)
    submission_svc.record_citizen_event(
        db, user_id=user.id, complaint_id=complaint.id, kind="official_acknowledged"
    )
    assert svc.eligibility(db, user_id=user.id, complaint_id=complaint.id, now=now).can_escalate
    submission_svc.record_citizen_event(
        db, user_id=user.id, complaint_id=complaint.id, kind="official_reply"
    )
    e = svc.eligibility(db, user_id=user.id, complaint_id=complaint.id, now=now)
    assert e.blockers == ["reply_recorded"]


def test_a_bounce_is_shown_but_does_not_block(db, storage, env):
    user, complaint, first, now = _ready(db, storage)
    submission_svc.record_provider_event(db, submission_id=first.id, kind="bounced")
    e = svc.eligibility(db, user_id=user.id, complaint_id=complaint.id, now=now)
    assert e.can_escalate and e.delivery_problem


# ---------- the draft ----------


def test_create_draft_is_a_locked_down_draft_and_sends_nothing(db, storage, env):
    user, complaint, first, now = _ready(db, storage)
    esc = _draft(db, user, complaint, now, note="  I called twice.  ")
    assert esc.status == "draft" and esc.level == 2 and esc.note == "I called twice."
    assert esc.from_submission_id == first.id and esc.approved_hash is None
    assert db.scalars(select(Submission)).all() == [first]  # nothing was sent
    d = svc.get_detail(db, user_id=user.id, escalation_id=esc.id, now=now)
    assert d.blockers == [] and len(d.review_hash) == 64
    assert d.previous_reference == first.reference
    assert d.facts["previous_authority_name"] == "SBPDCL Grievance Cell"
    assert d.facts["previous_response_days"] == 15 and d.facts["level"] == 2
    assert d.facts["next_authority_name"] == "SBPDCL Appellate Authority"
    assert d.facts["previous_source_url"] == "https://example.org/rules"


def test_asking_again_returns_the_same_escalation(db, storage, env):
    user, complaint, _, now = _ready(db, storage)
    esc = _draft(db, user, complaint, now)
    again, created = svc.create_draft(
        db, user_id=user.id, complaint_id=complaint.id, note="other", now=now
    )
    assert not created and again.id == esc.id and again.note is None
    e = svc.eligibility(db, user_id=user.id, complaint_id=complaint.id, now=now)
    assert e.existing_escalation_id == esc.id


def test_the_note_is_editable_only_while_a_draft_and_has_a_limit(db, storage, env):
    user, complaint, _, now = _ready(db, storage)
    esc = _draft(db, user, complaint, now)
    svc.update_note(db, user_id=user.id, escalation_id=esc.id, note=" new ")
    assert esc.note == "new"
    svc.update_note(db, user_id=user.id, escalation_id=esc.id, note="   ")
    assert esc.note is None
    with pytest.raises(svc.NoteTooLong):
        svc.update_note(db, user_id=user.id, escalation_id=esc.id, note="x" * 1001)
    _approve(db, user, esc, now)
    with pytest.raises(svc.NotADraft):
        svc.update_note(db, user_id=user.id, escalation_id=esc.id, note="late edit")


def test_another_users_escalation_is_not_found(db, storage, env):
    user, complaint, _, now = _ready(db, storage)
    esc = _draft(db, user, complaint, now)
    other = User()
    db.add(other)
    db.commit()
    for call in (
        lambda: svc.get_detail(db, user_id=other.id, escalation_id=esc.id),
        lambda: svc.update_note(db, user_id=other.id, escalation_id=esc.id, note="x"),
        lambda: svc.reopen(db, user_id=other.id, escalation_id=esc.id),
        lambda: svc.preview(db, user_id=other.id, escalation_id=esc.id),
    ):
        with pytest.raises(svc.EscalationNotFound):
            call()
    with pytest.raises(submission_svc.ComplaintNotFound):
        svc.create_draft(db, user_id=other.id, complaint_id=complaint.id, now=now)


# ---------- approval ----------


def test_approval_needs_the_hash_and_the_citizens_own_confirmation(db, storage, env):
    user, complaint, _, now = _ready(db, storage)
    esc = _draft(db, user, complaint, now)
    d = svc.get_detail(db, user_id=user.id, escalation_id=esc.id, now=now)
    common = {"user_id": user.id, "escalation_id": esc.id, "now": now}
    with pytest.raises(svc.ConfirmationRequired):
        svc.approve(db, review_hash=d.review_hash, no_reply_confirmed=False, **common)
    with pytest.raises(svc.ReviewChanged):
        svc.approve(db, review_hash="0" * 64, no_reply_confirmed=True, **common)
    assert esc.status == "draft" and esc.approved_hash is None
    svc.approve(db, review_hash=d.review_hash, no_reply_confirmed=True, **common)
    assert esc.status == "approved" and esc.approved_hash == d.review_hash
    assert esc.approved_at is not None and esc.approved_facts == d.facts
    with pytest.raises(svc.NotADraft):
        svc.approve(db, review_hash=d.review_hash, no_reply_confirmed=True, **common)


def test_editing_the_note_after_reviewing_makes_the_hash_stale(db, storage, env):
    user, complaint, _, now = _ready(db, storage)
    esc = _draft(db, user, complaint, now, note="first")
    d = svc.get_detail(db, user_id=user.id, escalation_id=esc.id, now=now)
    svc.update_note(db, user_id=user.id, escalation_id=esc.id, note="second")
    with pytest.raises(svc.ReviewChanged):
        svc.approve(
            db, user_id=user.id, escalation_id=esc.id, review_hash=d.review_hash,
            no_reply_confirmed=True, now=now,
        )  # fmt: skip


def test_a_changed_rule_makes_the_reviewed_hash_stale(db, storage, env):
    user, complaint, _, now = _ready(db, storage)
    esc = _draft(db, user, complaint, now)
    d = svc.get_detail(db, user_id=user.id, escalation_id=esc.id, now=now)
    env.use(rules=(base.RULE, {**L2_RULE, "authority_name": "A Different Authority"}))
    with pytest.raises(svc.ReviewChanged):
        svc.approve(
            db, user_id=user.id, escalation_id=esc.id, review_hash=d.review_hash,
            no_reply_confirmed=True, now=now,
        )  # fmt: skip


def test_a_reply_recorded_after_the_draft_blocks_approval(db, storage, env):
    user, complaint, _, now = _ready(db, storage)
    esc = _draft(db, user, complaint, now)
    d = svc.get_detail(db, user_id=user.id, escalation_id=esc.id, now=now)
    submission_svc.record_citizen_event(
        db, user_id=user.id, complaint_id=complaint.id, kind="official_reply"
    )
    with pytest.raises(svc.NotEligible) as err:
        svc.approve(
            db, user_id=user.id, escalation_id=esc.id, review_hash=d.review_hash,
            no_reply_confirmed=True, now=now,
        )  # fmt: skip
    assert err.value.blockers == ["reply_recorded"] and esc.status == "draft"


def test_reopen_returns_to_draft_and_clears_the_proof(db, storage, env):
    user, complaint, _, now = _ready(db, storage)
    esc = _draft(db, user, complaint, now)
    with pytest.raises(svc.NotApproved):
        svc.reopen(db, user_id=user.id, escalation_id=esc.id)  # a draft cannot be reopened
    _approve(db, user, esc, now)
    svc.reopen(db, user_id=user.id, escalation_id=esc.id)
    assert esc.status == "draft"
    assert esc.approved_at is None and esc.approved_hash is None and esc.approved_facts is None
    _approve(db, user, esc, now)  # approval has to be given again
    assert esc.status == "approved"


def test_audit_events_hold_ids_and_hashes_never_text(db, storage, env):
    user, complaint, _, now = _ready(db, storage)
    esc = _draft(db, user, complaint, now, note="PRIVATE NOTE 9876500000")
    svc.update_note(db, user_id=user.id, escalation_id=esc.id, note="PRIVATE EDIT 9876500000")
    _approve(db, user, esc, now)
    svc.reopen(db, user_id=user.id, escalation_id=esc.id)
    actions = _actions(db)
    for name in ("created", "edited", "approved", "reopened"):
        assert f"escalation.{name}" in actions
    dump = json.dumps([a.event_metadata for a in db.scalars(select(AuditEvent))])
    assert "PRIVATE" not in dump and "9876500000" not in dump and "sparks" not in dump


# ---------- preview and send ----------


def test_preview_of_a_draft_is_blocked_and_of_an_approved_one_names_the_level_2_office(
    db, storage, env
):
    user, complaint, _, now = _ready(db, storage)
    esc = _draft(db, user, complaint, now)
    p = svc.preview(db, user_id=user.id, escalation_id=esc.id, now=now)
    assert "not_approved" in p.blockers and not p.can_submit and p.send_hash is None
    _approve(db, user, esc, now)
    p = svc.preview(db, user_id=user.id, escalation_id=esc.id, now=now)
    assert p.can_submit and p.blockers == [] and len(p.send_hash) == 64
    assert p.recipient.id == "sbpdcl-appeal" and p.recipient.email == "appeal@example.org"
    assert [m["kind"] for m in p.manifest] == ["video"]


def test_an_approved_escalation_goes_out_once_to_the_level_2_office(db, storage, env):
    user, complaint, first, now = _ready(db, storage)
    esc = _draft(db, user, complaint, now, note="I called twice.")
    _approve(db, user, esc, now)
    result, sender = _send(db, storage, user, esc, now)
    s = result.submission
    assert not result.replayed and s.status == "sent" and s.level == 2
    assert s.escalation_id == esc.id and s.approved_hash == esc.approved_hash
    assert s.recipient_id == "sbpdcl-appeal" and s.recipient_email == "appeal@example.org"
    assert s.reference != first.reference and s.reference.startswith("JA-")
    db.refresh(esc)
    db.refresh(complaint)
    assert esc.status == "submitted" and complaint.status == "submitted"

    (mail,) = sender.outbox
    assert mail.to == "appeal@example.org"
    assert s.reference in mail.subject and "Escalation (level 2)" in mail.subject
    body = " ".join(mail.text_body.split())  # the email is hard-wrapped: compare without breaks
    assert first.reference in body and s.reference in body  # both references
    assert "SBPDCL Grievance Cell" in body and "15 days" in body
    assert "https://example.org/rules" in body and "SBPDCL Appellate Authority" in body
    assert "The consumer states that no reply has been received" in body
    assert "I called twice." in body and base.SECRET in body  # the note and the full complaint
    assert "citizen@example.org" not in body  # the citizen's contact is never added


def test_sending_twice_with_the_same_key_never_sends_twice(db, storage, env):
    user, complaint, _, now = _ready(db, storage)
    esc = _draft(db, user, complaint, now)
    _approve(db, user, esc, now)
    p = svc.preview(db, user_id=user.id, escalation_id=esc.id, now=now)
    sender = ConsoleEmailSender()
    args = {"user_id": user.id, "escalation_id": esc.id, "send_hash": p.send_hash, "now": now}
    first = svc.submit(db, sender, storage, idempotency_key="escalate-key-1", **args)
    again = svc.submit(db, sender, storage, idempotency_key="escalate-key-1", **args)
    assert again.replayed and again.submission.id == first.submission.id
    assert len(sender.outbox) == 1
    with pytest.raises(submission_svc.AlreadySubmitted):  # a new key after sending
        svc.submit(db, sender, storage, idempotency_key="escalate-key-2", **args)
    assert len(sender.outbox) == 1


def test_a_key_from_the_first_complaint_cannot_replay_an_escalation(db, storage, env):
    user, complaint, _, now = _ready(db, storage)
    esc = _draft(db, user, complaint, now)
    _approve(db, user, esc, now)
    p = svc.preview(db, user_id=user.id, escalation_id=esc.id, now=now)
    with pytest.raises(submission_svc.IdempotencyKeyReused):
        svc.submit(
            db,
            ConsoleEmailSender(),
            storage,
            user_id=user.id,
            escalation_id=esc.id,
            idempotency_key="key-00000001",
            send_hash=p.send_hash,
            now=now,
        )  # fmt: skip  (that key sent the level-1 complaint)
    with pytest.raises(submission_svc.InvalidIdempotencyKey):
        svc.submit(
            db, ConsoleEmailSender(), storage, user_id=user.id, escalation_id=esc.id,
            idempotency_key="bad key!", send_hash=p.send_hash, now=now,
        )  # fmt: skip


def test_a_draft_cannot_be_sent_and_a_wrong_hash_sends_nothing(db, storage, env):
    user, complaint, _, now = _ready(db, storage)
    esc = _draft(db, user, complaint, now)
    sender = ConsoleEmailSender()
    with pytest.raises(svc.NotApproved):
        svc.submit(
            db, sender, storage, user_id=user.id, escalation_id=esc.id,
            idempotency_key="escalate-key-1", send_hash="0" * 64, now=now,
        )  # fmt: skip
    _approve(db, user, esc, now)
    with pytest.raises(submission_svc.SendChanged):
        svc.submit(
            db, sender, storage, user_id=user.id, escalation_id=esc.id,
            idempotency_key="escalate-key-1", send_hash="0" * 64, now=now,
        )  # fmt: skip
    assert sender.outbox == [] and len(db.scalars(select(Submission)).all()) == 1


def test_a_changed_recipient_after_the_preview_sends_nothing(db, storage, env):
    user, complaint, _, now = _ready(db, storage)
    esc = _draft(db, user, complaint, now)
    _approve(db, user, esc, now)
    p = svc.preview(db, user_id=user.id, escalation_id=esc.id, now=now)
    env.use(recipients=(base.RECIPIENT, {**L2_RECIPIENT, "email": "someone-else@example.org"}))
    sender = ConsoleEmailSender()
    with pytest.raises(submission_svc.SendChanged):
        svc.submit(
            db, sender, storage, user_id=user.id, escalation_id=esc.id,
            idempotency_key="escalate-key-1", send_hash=p.send_hash, now=now,
        )  # fmt: skip
    assert sender.outbox == []


def test_a_rule_change_after_approval_blocks_sending(db, storage, env):
    user, complaint, _, now = _ready(db, storage)
    esc = _draft(db, user, complaint, now)
    _approve(db, user, esc, now)
    p = svc.preview(db, user_id=user.id, escalation_id=esc.id, now=now)
    env.use(rules=(base.RULE, {**L2_RULE, "authority_name": "A Different Authority"}))
    assert (
        "approval_outdated"
        in svc.preview(db, user_id=user.id, escalation_id=esc.id, now=now).blockers
    )
    sender = ConsoleEmailSender()
    with pytest.raises(submission_svc.ApprovalOutdated):
        svc.submit(
            db, sender, storage, user_id=user.id, escalation_id=esc.id,
            idempotency_key="escalate-key-1", send_hash=p.send_hash, now=now,
        )  # fmt: skip
    assert sender.outbox == []


def test_a_reply_recorded_after_approval_blocks_sending(db, storage, env):
    user, complaint, _, now = _ready(db, storage)
    esc = _draft(db, user, complaint, now)
    _approve(db, user, esc, now)
    p = svc.preview(db, user_id=user.id, escalation_id=esc.id, now=now)
    submission_svc.record_citizen_event(
        db, user_id=user.id, complaint_id=complaint.id, kind="official_reply"
    )
    sender = ConsoleEmailSender()
    with pytest.raises(svc.NotEligible) as err:
        svc.submit(
            db, sender, storage, user_id=user.id, escalation_id=esc.id,
            idempotency_key="escalate-key-1", send_hash=p.send_hash, now=now,
        )  # fmt: skip
    assert err.value.blockers == ["reply_recorded"] and sender.outbox == []


def test_losing_the_recipient_after_approval_sends_nothing(db, storage, env):
    user, complaint, _, now = _ready(db, storage)
    esc = _draft(db, user, complaint, now)
    _approve(db, user, esc, now)
    p = svc.preview(db, user_id=user.id, escalation_id=esc.id, now=now)
    env.use(recipients=(base.RECIPIENT,))
    sender = ConsoleEmailSender()
    with pytest.raises(recipients_mod.RecipientUnavailable):
        svc.submit(
            db, sender, storage, user_id=user.id, escalation_id=esc.id,
            idempotency_key="escalate-key-1", send_hash=p.send_hash, now=now,
        )  # fmt: skip
    assert sender.outbox == []


def test_a_failed_send_leaves_the_escalation_approved_and_can_be_retried(db, storage, env):
    user, complaint, _, now = _ready(db, storage)
    esc = _draft(db, user, complaint, now)
    _approve(db, user, esc, now)
    p = svc.preview(db, user_id=user.id, escalation_id=esc.id, now=now)

    class Failing:  # follows the adapter contract: a short code, never provider details
        def send(self, message):
            raise EmailDeliveryError("smtp_error")

    failing = Failing()
    with pytest.raises(submission_svc.SubmissionFailed) as err:
        svc.submit(
            db, failing, storage, user_id=user.id, escalation_id=esc.id,
            idempotency_key="escalate-key-1", send_hash=p.send_hash, now=now,
        )  # fmt: skip
    assert err.value.submission.status == "failed" and err.value.submission.level == 2
    assert err.value.submission.error_code == "smtp_error"
    db.refresh(esc)
    assert esc.status == "approved"
    sender = ConsoleEmailSender()
    again = svc.submit(
        db, sender, storage, user_id=user.id, escalation_id=esc.id,
        idempotency_key="escalate-key-2", send_hash=p.send_hash, now=now,
    )  # fmt: skip
    assert again.submission.status == "sent" and len(sender.outbox) == 1


def test_a_pending_attempt_blocks_a_second_one_and_a_reopen(db, storage, env):
    user, complaint, _, now = _ready(db, storage)
    esc = _draft(db, user, complaint, now)
    _approve(db, user, esc, now)
    p = svc.preview(db, user_id=user.id, escalation_id=esc.id, now=now)
    db.add(
        Submission(
            complaint_id=complaint.id, user_id=user.id, level=2, escalation_id=esc.id,
            idempotency_key="crashed-key-1", status="pending", reference="JA-CRASHED00001",
            approved_hash=esc.approved_hash, send_hash=p.send_hash, recipient_id="x",
            recipient_name="x", recipient_email="x@example.org", attachment_manifest=[],
        )
    )  # fmt: skip
    db.commit()
    assert (
        "submission_in_progress"
        in svc.preview(db, user_id=user.id, escalation_id=esc.id, now=now).blockers
    )
    with pytest.raises(submission_svc.SubmissionInProgress):
        svc.submit(
            db, ConsoleEmailSender(), storage, user_id=user.id, escalation_id=esc.id,
            idempotency_key="escalate-key-1", send_hash=p.send_hash, now=now,
        )  # fmt: skip
    with pytest.raises(submission_svc.SubmissionInProgress):
        svc.reopen(db, user_id=user.id, escalation_id=esc.id)


def test_the_send_is_rate_limited_with_the_other_submissions(db, storage, env, monkeypatch):
    user, complaint, _, now = _ready(db, storage)
    esc = _draft(db, user, complaint, now)
    _approve(db, user, esc, now)
    p = svc.preview(db, user_id=user.id, escalation_id=esc.id, now=now)
    monkeypatch.setattr(svc, "get_settings", lambda: Settings(submission_max_per_hour=1))
    with pytest.raises(submission_svc.RateLimited):  # the level-1 send already used the hour
        svc.submit(
            db, ConsoleEmailSender(), storage, user_id=user.id, escalation_id=esc.id,
            idempotency_key="escalate-key-1", send_hash=p.send_hash, now=now,
        )  # fmt: skip


def test_sent_audit_events_carry_the_level_and_no_text(db, storage, env):
    user, complaint, _, now = _ready(db, storage)
    esc = _draft(db, user, complaint, now, note="PRIVATE NOTE")
    _approve(db, user, esc, now)
    _send(db, storage, user, esc, now)
    sent = [a for a in db.scalars(select(AuditEvent)) if a.action == "submission.sent"]
    assert [a.event_metadata["level"] for a in sent if "level" in a.event_metadata] == [2]
    dump = json.dumps([a.event_metadata for a in db.scalars(select(AuditEvent))])
    assert "PRIVATE" not in dump and base.SECRET not in dump


def test_the_sent_escalation_keeps_what_was_approved_when_the_rules_change(db, storage, env):
    user, complaint, _, now = _ready(db, storage)
    esc = _draft(db, user, complaint, now)
    _approve(db, user, esc, now)
    _send(db, storage, user, esc, now)
    env.use(rules=(base.RULE,), recipients=(base.RECIPIENT,))  # the rules file loses level 2
    d = svc.get_detail(db, user_id=user.id, escalation_id=esc.id, now=now)
    assert d.blockers == ["already_submitted"]
    assert d.facts["next_authority_name"] == "SBPDCL Appellate Authority"  # the approved copy


# ---------- how the rest of the system treats an escalated complaint ----------


def test_the_acknowledgement_attaches_to_the_latest_level_sent(db, storage, env):
    user, complaint, first, now = _ready(db, storage)
    esc = _draft(db, user, complaint, now)
    _approve(db, user, esc, now)
    result, _ = _send(db, storage, user, esc, now)
    assert submission_svc.latest_sent(db, complaint.id).id == result.submission.id
    event = submission_svc.record_citizen_event(
        db, user_id=user.id, complaint_id=complaint.id, kind="official_acknowledged"
    )
    assert event.submission_id == result.submission.id
    views = submission_svc.list_submissions(db, user_id=user.id, complaint_id=complaint.id)
    assert [v.submission.level for v in views] == [1, 2]
    assert [v.acknowledged for v in views] == [False, True]


def test_an_escalated_complaint_is_not_reminded_twice_or_from_the_wrong_clock(db, storage, env):
    user, complaint, first, now = _ready(db, storage)
    esc = _draft(db, user, complaint, now)
    _approve(db, user, esc, now)
    _send(db, storage, user, esc, now)
    # Far in the future both clocks have run out; still exactly one level-1 reminder, tied to the
    # level-1 submission (level 2's sent_at must not restart or duplicate the level-1 reminder).
    run = reminders_svc.send_due_reminders(
        db, ConsoleEmailSender(), now=datetime.now(UTC) + timedelta(days=400)
    )
    assert run.considered == 1 and run.created == 1
    (reminder,) = db.scalars(select(Reminder))
    assert reminder.level == 1 and reminder.submission_id == first.id


def test_the_next_level_works_the_same_way_and_the_chain_ends(db, storage, env):
    user, complaint, _, now = _ready(db, storage)
    env.use(
        recipients=(base.RECIPIENT, L2_RECIPIENT, L3_RECIPIENT),
        rules=(base.RULE, L2_RULE, L3_RULE),
    )
    esc2 = _draft(db, user, complaint, now)
    _approve(db, user, esc2, now)
    result2, _ = _send(db, storage, user, esc2, now)
    # level 2 has 30 days, counted from when the level-2 message was sent
    soon = _after(result2.submission, 29)
    assert svc.eligibility(db, user_id=user.id, complaint_id=complaint.id, now=soon).blockers == [
        "not_due"
    ]
    later = _after(result2.submission, 31)
    e = svc.eligibility(db, user_id=user.id, complaint_id=complaint.id, now=later)
    assert (
        e.can_escalate
        and e.level == 3
        and e.previous_authority_name == "SBPDCL Appellate Authority"
    )
    esc3 = _draft(db, user, complaint, later)
    _approve(db, user, esc3, later)
    result3, sender = _send(db, storage, user, esc3, later, key="escalate-key-3")
    assert result3.submission.level == 3 and sender.outbox[0].to == "ombudsman@example.org"
    # the top of the verified chain: nothing further exists
    end = svc.eligibility(
        db, user_id=user.id, complaint_id=complaint.id, now=_after(result3.submission, 50)
    )
    assert end.blockers == ["no_next_authority"]


def test_a_reply_to_level_2_is_what_blocks_level_3(db, storage, env):
    user, complaint, _, now = _ready(db, storage)
    env.use(
        recipients=(base.RECIPIENT, L2_RECIPIENT, L3_RECIPIENT),
        rules=(base.RULE, L2_RULE, L3_RULE),
    )
    esc2 = _draft(db, user, complaint, now)
    _approve(db, user, esc2, now)
    result2, _ = _send(db, storage, user, esc2, now)
    submission_svc.record_citizen_event(
        db, user_id=user.id, complaint_id=complaint.id, kind="official_reply"
    )  # recorded on the level-2 submission
    later = _after(result2.submission, 31)
    e = svc.eligibility(db, user_id=user.id, complaint_id=complaint.id, now=later)
    assert e.blockers == ["reply_recorded"]


def test_the_first_submission_flow_is_unchanged_by_a_level_2_office_on_file(db, storage, env):
    # Phase 6 still resolves exactly one level-1 recipient with a level-2 office in the same file.
    user, complaint, first, _ = _ready(db, storage)
    assert first.level == 1 and first.escalation_id is None
    assert first.recipient_id == "sbpdcl-test"


# ---------- rules the database enforces ----------


def _escalation_row(db, user, complaint, first, **over):
    row = Escalation(
        complaint_id=complaint.id, user_id=user.id, level=2, from_submission_id=first.id,
        status="draft", **over,
    )  # fmt: skip
    db.add(row)
    return row


def _submission_row(db, user, complaint, **over):
    fields = {
        "complaint_id": complaint.id, "user_id": user.id, "level": 1,
        "idempotency_key": f"k-{uuid.uuid4().hex}", "status": "failed",
        "reference": f"JA-{uuid.uuid4().hex[:12].upper()}", "approved_hash": "a" * 64,
        "send_hash": "b" * 64, "recipient_id": "x", "recipient_name": "x",
        "recipient_email": "x@example.org", "attachment_manifest": [],
    }  # fmt: skip
    fields.update(over)
    row = Submission(**fields)
    db.add(row)
    return row


def test_the_database_allows_one_escalation_per_complaint_and_level(db, storage, env):
    user, complaint, first, _ = _ready(db, storage)
    _escalation_row(db, user, complaint, first)
    db.commit()
    _escalation_row(db, user, complaint, first)
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()


def test_the_database_refuses_an_escalation_without_proof_or_with_a_bad_level(db, storage, env):
    user, complaint, first, _ = _ready(db, storage)
    for bad in ({"status": "approved"}, {"status": "submitted"}, {"level": 1}, {"level": 6}):
        row = _escalation_row(db, user, complaint, first)
        for k, v in bad.items():
            setattr(row, k, v)
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()
    row = _escalation_row(db, user, complaint, first)
    row.status, row.approved_at = "approved", datetime.now(UTC)
    row.approved_hash, row.approved_facts = "c" * 64, {"level": 2}
    db.commit()  # with full proof it is accepted


def test_the_database_ties_submission_level_to_an_escalation(db, storage, env):
    user, complaint, first, _ = _ready(db, storage)
    esc = _escalation_row(db, user, complaint, first)
    db.commit()
    for bad in (
        {"level": 2, "escalation_id": None},  # an escalation message with no escalation
        {"level": 1, "escalation_id": esc.id},  # the first complaint cannot point at one
        {"level": 0},
    ):
        _submission_row(db, user, complaint, **bad)
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()
    _submission_row(db, user, complaint, level=2, escalation_id=esc.id)
    db.commit()


def test_one_live_submission_per_level_but_not_across_levels(db, storage, env):
    user, complaint, first, _ = _ready(db, storage)  # level 1 is live (sent)
    esc = _escalation_row(db, user, complaint, first)
    db.commit()
    _submission_row(db, user, complaint, level=1, status="pending")
    with pytest.raises(IntegrityError):  # a second live level-1 row
        db.commit()
    db.rollback()
    _submission_row(db, user, complaint, level=2, escalation_id=esc.id, status="pending")
    db.commit()  # a live level-2 row next to the live level-1 row is fine
    _submission_row(db, user, complaint, level=2, escalation_id=esc.id, status="pending")
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()
    _submission_row(db, user, complaint, level=2, escalation_id=esc.id, status="failed")
    db.commit()  # failed attempts never count


def test_existing_complaint_flow_still_locks_a_submitted_complaint(db, storage, env):
    _, complaint, _, _ = _ready(db, storage)
    assert db.get(Complaint, complaint.id).status == "submitted"
    assert list(db.scalars(select(SubmissionEvent))) == []
