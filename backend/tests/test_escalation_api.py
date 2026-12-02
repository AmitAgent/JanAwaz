import uuid
from datetime import timedelta
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.api.deps import get_current_user_id, get_email_sender, get_storage
from app.db.session import get_db
from app.main import app
from app.models import User
from app.services.complaints import create_draft_complaint
from app.services.connections import link_connection
from app.services.email_sender import ConsoleEmailSender, EmailDeliveryError
from tests import test_escalation as base

_ready, env, storage = base._ready, base.env, base.storage  # shared fixtures, found by name
KEY = {"Idempotency-Key": "escalate-key-1"}
NIL = uuid.UUID(int=0)
SEND = {"send_hash": "0" * 64, "confirm": True}


@pytest.fixture
def ctx(db, storage, env):
    user, complaint, first, now = _ready(db, storage)
    # Make "now" real: move the level-1 send into the past so the 15 days have passed.
    first.sent_at = first.sent_at - timedelta(days=20)
    db.commit()
    sender = ConsoleEmailSender()
    current = {"id": user.id}
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_storage] = lambda: storage
    app.dependency_overrides[get_current_user_id] = lambda: current["id"]
    app.dependency_overrides[get_email_sender] = lambda: sender
    yield SimpleNamespace(
        client=TestClient(app), user=user, complaint=complaint, first=first, sender=sender,
        current=current, db=db, env=env,
    )  # fmt: skip
    app.dependency_overrides.clear()


def _c(ctx, tail):
    return f"/complaints/{ctx.complaint.id}/{tail}"


def _draft(ctx, note=None):
    r = ctx.client.post(_c(ctx, "escalations"), json={"note": note})
    assert r.status_code == 201, r.text
    return r.json()


def _approve_body(esc):
    return {"review_hash": esc["review_hash"], "confirm": True, "no_reply_confirmed": True}


def _approved(ctx, note=None):
    esc = _draft(ctx, note)
    r = ctx.client.post(f"/escalations/{esc['id']}/approve", json=_approve_body(esc))
    assert r.status_code == 200, r.text
    return r.json()


def _send_body(ctx, esc):
    p = ctx.client.get(f"/escalations/{esc['id']}/submission-preview").json()
    return {"send_hash": p["send_hash"], "confirm": True}


def test_endpoints_need_login():
    client = TestClient(app)
    for method, path in [
        ("get", f"/complaints/{NIL}/escalation-eligibility"),
        ("post", f"/complaints/{NIL}/escalations"),
        ("get", f"/complaints/{NIL}/escalations"),
        ("get", f"/escalations/{NIL}"),
        ("patch", f"/escalations/{NIL}"),
        ("post", f"/escalations/{NIL}/approve"),
        ("post", f"/escalations/{NIL}/reopen"),
        ("get", f"/escalations/{NIL}/submission-preview"),
        ("post", f"/escalations/{NIL}/submissions"),
    ]:
        assert getattr(client, method)(path).status_code == 401, path


def test_eligibility_says_why_and_creates_nothing(ctx):
    r = ctx.client.get(_c(ctx, "escalation-eligibility"))
    assert r.status_code == 200
    e = r.json()
    assert e["can_escalate"] is True and e["next_level"] == 2 and e["blockers"] == []
    assert e["previous_authority_name"] == "SBPDCL Grievance Cell" and e["response_days"] == 15
    assert e["next_authority_name"] == "SBPDCL Appellate Authority"
    assert e["existing_escalation_id"] is None
    assert ctx.client.get(_c(ctx, "escalations")).json() == []


def test_eligibility_blocked_without_a_verified_next_level(ctx):
    ctx.env.use(rules=(base.base.RULE,))
    e = ctx.client.get(_c(ctx, "escalation-eligibility")).json()
    assert e["can_escalate"] is False and e["blockers"] == ["no_next_authority"]
    r = ctx.client.post(_c(ctx, "escalations"), json={})
    assert r.status_code == 409
    assert r.json()["detail"]["blockers"] == ["no_next_authority"]


def test_create_returns_a_reviewable_draft_and_sends_nothing(ctx):
    esc = _draft(ctx, note="I called twice.")
    assert esc["status"] == "draft" and esc["level"] == 2 and esc["note"] == "I called twice."
    assert esc["blockers"] == [] and len(esc["review_hash"]) == 64
    f = esc["facts"]
    assert f["previous_reference"] == ctx.first.reference
    assert f["previous_authority_name"] == "SBPDCL Grievance Cell"
    assert f["previous_response_days"] == 15 and f["next_authority_name"].endswith("Authority")
    assert ctx.sender.outbox == []
    again = ctx.client.post(_c(ctx, "escalations"), json={})
    assert again.status_code == 200 and again.json()["id"] == esc["id"]
    assert [x["id"] for x in ctx.client.get(_c(ctx, "escalations")).json()] == [esc["id"]]
    assert (
        ctx.client.get(_c(ctx, "escalation-eligibility")).json()["existing_escalation_id"]
        == (esc["id"])
    )


def test_a_too_long_note_is_refused(ctx):
    assert ctx.client.post(_c(ctx, "escalations"), json={"note": "x" * 1001}).status_code == 422
    esc = _draft(ctx)
    r = ctx.client.patch(f"/escalations/{esc['id']}", json={"note": "x" * 1001})
    assert r.status_code == 422


def test_edit_the_note_then_approve_needs_the_new_hash(ctx):
    esc = _draft(ctx, note="first")
    edited = ctx.client.patch(f"/escalations/{esc['id']}", json={"note": "second"})
    assert edited.status_code == 200 and edited.json()["note"] == "second"
    assert edited.json()["review_hash"] != esc["review_hash"]
    stale = ctx.client.post(f"/escalations/{esc['id']}/approve", json=_approve_body(esc))
    assert stale.status_code == 409
    fresh = ctx.client.post(f"/escalations/{esc['id']}/approve", json=_approve_body(edited.json()))
    assert fresh.status_code == 200 and fresh.json()["status"] == "approved"
    assert fresh.json()["approved_at"] is not None
    assert ctx.client.patch(f"/escalations/{esc['id']}", json={"note": "late"}).status_code == 409


def test_approve_needs_both_confirmations(ctx):
    esc = _draft(ctx)
    base_body = _approve_body(esc)
    for missing in ("confirm", "no_reply_confirmed"):
        for value in (False, None):
            body = {**base_body, missing: value}
            r = ctx.client.post(f"/escalations/{esc['id']}/approve", json=body)
            assert r.status_code == 422, (missing, value)
    body = {k: v for k, v in base_body.items() if k != "no_reply_confirmed"}
    assert ctx.client.post(f"/escalations/{esc['id']}/approve", json=body).status_code == 422
    assert ctx.client.get(f"/escalations/{esc['id']}").json()["status"] == "draft"


def test_approving_after_a_reply_was_recorded_is_refused(ctx):
    esc = _draft(ctx)
    ack = ctx.client.post(_c(ctx, "acknowledgements"), json={"kind": "official_reply"})
    assert ack.status_code == 201
    r = ctx.client.post(f"/escalations/{esc['id']}/approve", json=_approve_body(esc))
    assert r.status_code == 409 and r.json()["detail"]["blockers"] == ["reply_recorded"]


def test_reopen(ctx):
    esc = _approved(ctx)
    r = ctx.client.post(f"/escalations/{esc['id']}/reopen")
    assert r.status_code == 200 and r.json()["status"] == "draft"
    assert r.json()["approved_at"] is None
    assert ctx.client.post(f"/escalations/{esc['id']}/reopen").status_code == 409  # now a draft


def test_preview_then_full_send_replay_and_listing(ctx):
    esc = _approved(ctx, note="I called twice.")
    p = ctx.client.get(f"/escalations/{esc['id']}/submission-preview").json()
    assert p["can_submit"] and p["blockers"] == [] and len(p["send_hash"]) == 64
    assert p["level"] == 2 and p["recipient"]["email"] == "appeal@example.org"
    assert [a["kind"] for a in p["attachments"]] == ["video"]
    body = {"send_hash": p["send_hash"], "confirm": True}

    first = ctx.client.post(f"/escalations/{esc['id']}/submissions", json=body, headers=KEY)
    assert first.status_code == 201, first.text
    s = first.json()
    assert s["status"] == "sent" and s["level"] == 2 and s["escalation_id"] == esc["id"]
    assert s["recipient_name"] == "SBPDCL Appellate Office" and s["acknowledged"] is False
    assert len(ctx.sender.outbox) == 1

    again = ctx.client.post(f"/escalations/{esc['id']}/submissions", json=body, headers=KEY)
    assert again.status_code == 200 and again.json()["id"] == s["id"]
    assert len(ctx.sender.outbox) == 1
    new_key = {"Idempotency-Key": "escalate-key-2"}
    third = ctx.client.post(f"/escalations/{esc['id']}/submissions", json=body, headers=new_key)
    assert third.status_code == 409 and len(ctx.sender.outbox) == 1

    assert ctx.client.get(f"/escalations/{esc['id']}").json()["status"] == "submitted"
    listed = ctx.client.get(_c(ctx, "submissions")).json()
    assert [x["level"] for x in listed] == [1, 2]  # the first complaint, then the escalation
    assert listed[0]["escalation_id"] is None

    # the citizen's later report is about the office they are now waiting on (level 2)
    ack = ctx.client.post(_c(ctx, "acknowledgements"), json={"kind": "official_acknowledged"})
    assert ack.status_code == 201
    listed = ctx.client.get(_c(ctx, "submissions")).json()
    assert [x["acknowledged"] for x in listed] == [False, True]


def test_the_submit_body_needs_confirm_and_a_valid_key(ctx):
    esc = _approved(ctx)
    body = _send_body(ctx, esc)
    url = f"/escalations/{esc['id']}/submissions"
    assert ctx.client.post(url, json={**body, "confirm": False}, headers=KEY).status_code == 422
    assert ctx.client.post(url, json=body).status_code == 422  # no Idempotency-Key header
    assert ctx.client.post(url, json=body, headers={"Idempotency-Key": "no"}).status_code == 422
    assert ctx.sender.outbox == []


def test_a_draft_cannot_be_sent(ctx):
    esc = _draft(ctx)
    r = ctx.client.post(
        f"/escalations/{esc['id']}/submissions",
        json=SEND,
        headers=KEY,
    )
    assert r.status_code == 409 and ctx.sender.outbox == []
    p = ctx.client.get(f"/escalations/{esc['id']}/submission-preview").json()
    assert "not_approved" in p["blockers"] and p["can_submit"] is False


def test_a_stale_send_hash_sends_nothing(ctx):
    esc = _approved(ctx)
    ctx.env.use(recipients=(base.base.RECIPIENT, {**base.L2_RECIPIENT, "email": "new@example.org"}))
    r = ctx.client.post(
        f"/escalations/{esc['id']}/submissions",
        json=SEND,
        headers=KEY,
    )
    assert r.status_code == 409 and ctx.sender.outbox == []


def test_losing_the_recipient_after_approval_is_a_503_and_sends_nothing(ctx):
    esc = _approved(ctx)
    body = _send_body(ctx, esc)
    ctx.env.use(recipients=(base.base.RECIPIENT,))
    r = ctx.client.post(f"/escalations/{esc['id']}/submissions", json=body, headers=KEY)
    assert r.status_code == 503 and ctx.sender.outbox == []


def test_a_provider_failure_is_a_502_without_details_and_can_be_retried(ctx):
    esc = _approved(ctx)
    body = _send_body(ctx, esc)

    class Failing:
        def send(self, message):
            raise EmailDeliveryError("smtp_error")

    app.dependency_overrides[get_email_sender] = lambda: Failing()
    r = ctx.client.post(f"/escalations/{esc['id']}/submissions", json=body, headers=KEY)
    assert r.status_code == 502 and "smtp" not in r.text
    again = ctx.client.post(f"/escalations/{esc['id']}/submissions", json=body, headers=KEY)
    assert again.status_code == 409  # the failed attempt cannot be replayed with the same key
    app.dependency_overrides[get_email_sender] = lambda: ctx.sender
    retry = ctx.client.post(
        f"/escalations/{esc['id']}/submissions",
        json=body,
        headers={"Idempotency-Key": "escalate-key-2"},
    )
    assert retry.status_code == 201 and len(ctx.sender.outbox) == 1


def test_another_users_escalation_and_complaint_are_not_found(ctx):
    esc = _draft(ctx)
    other = User()
    ctx.db.add(other)
    ctx.db.commit()
    ctx.current["id"] = other.id
    for method, path, kw in [
        ("get", _c(ctx, "escalation-eligibility"), {}),
        ("post", _c(ctx, "escalations"), {"json": {}}),
        ("get", _c(ctx, "escalations"), {}),
        ("get", f"/escalations/{esc['id']}", {}),
        ("patch", f"/escalations/{esc['id']}", {"json": {"note": "x"}}),
        ("post", f"/escalations/{esc['id']}/approve", {"json": _approve_body(esc)}),
        ("post", f"/escalations/{esc['id']}/reopen", {}),
        ("get", f"/escalations/{esc['id']}/submission-preview", {}),
        ("post", f"/escalations/{esc['id']}/submissions", {"json": SEND, "headers": KEY}),
    ]:  # fmt: skip
        assert getattr(ctx.client, method)(path, **kw).status_code == 404, path
    assert ctx.sender.outbox == []


def test_an_unsent_complaint_has_nothing_to_escalate(db, storage, env):
    user = User()
    db.add(user)
    db.commit()
    current = {"id": user.id}
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user_id] = lambda: current["id"]
    try:
        conn = link_connection(db, user_id=user.id, discom="SBPDCL", ca_number="AB12345")
        c = create_draft_complaint(db, user_id=user.id, connection_id=conn.id, category="no_power")
        client = TestClient(app)
        e = client.get(f"/complaints/{c.id}/escalation-eligibility").json()
        assert e["can_escalate"] is False and e["blockers"] == ["not_submitted"]
        assert client.post(f"/complaints/{c.id}/escalations", json={}).status_code == 409
    finally:
        app.dependency_overrides.clear()
