import io
import json
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.api import deps
from app.api.deps import get_current_user_id, get_email_sender, get_storage
from app.core.config import Settings
from app.db.session import get_db
from app.main import app
from app.models import User
from app.services import approval
from app.services import media as media_svc
from app.services import recipients as recipients_mod
from app.services import submission as svc
from app.services.complaints import create_draft_complaint
from app.services.connections import link_connection
from app.services.email_sender import ConsoleEmailSender, EmailDeliveryError, SmtpEmailSender
from app.services.storage import LocalDiskStorage

MP4 = b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 64
RECIPIENT = {
    "id": "sbpdcl-test",
    "discom": "SBPDCL",
    "categories": ["*"],
    "name": "SBPDCL Test Office",
    "email": "office@example.org",
    "official_source_url": "https://example.org/contact",
    "verified_on": "2026-12-02",
    "verified_by": "tester",
    "active": True,
}
KEY = {"Idempotency-Key": "key-00000001"}


class FailingSender:
    def send(self, message):
        raise EmailDeliveryError("smtp_error: password hunter2 rejected")


@pytest.fixture
def ctx(db, tmp_path, monkeypatch):
    path = tmp_path / "recipients.json"
    path.write_text(json.dumps({"recipients": [RECIPIENT]}))
    s = Settings(recipients_file=str(path))
    monkeypatch.setattr(svc, "get_settings", lambda: s)
    monkeypatch.setattr(recipients_mod, "get_settings", lambda: s)

    storage = LocalDiskStorage(tmp_path / "media")
    user = User()
    db.add(user)
    db.commit()
    conn = link_connection(db, user_id=user.id, discom="SBPDCL", ca_number="AB12345")
    complaint = create_draft_complaint(
        db,
        user_id=user.id,
        connection_id=conn.id,
        category="no_power",
        title="No power since morning",
        description="The line to our house sparks every evening.",
    )
    media_svc.add_media(
        db,
        storage,
        user_id=user.id,
        complaint_id=complaint.id,
        kind="video",
        stream=io.BytesIO(MP4),
        client_captured_at=datetime.now(UTC),
    )
    h = approval.review(db, user_id=user.id, complaint_id=complaint.id).review_hash
    approval.approve(db, user_id=user.id, complaint_id=complaint.id, review_hash=h)

    sender = ConsoleEmailSender()
    current = {"id": user.id}
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_storage] = lambda: storage
    app.dependency_overrides[get_current_user_id] = lambda: current["id"]
    app.dependency_overrides[get_email_sender] = lambda: sender
    yield SimpleNamespace(
        client=TestClient(app), user=user, complaint=complaint, current=current, sender=sender,
        db=db,
    )  # fmt: skip
    app.dependency_overrides.clear()


def _url(c, tail):
    return f"/complaints/{c.complaint.id}/{tail}"


def _body(c):
    h = c.client.get(_url(c, "submission-preview")).json()["send_hash"]
    return {"send_hash": h, "confirm": True}


def test_endpoints_need_login():
    client = TestClient(app)
    for method, path in [
        ("get", "/complaints/00000000-0000-0000-0000-000000000000/submission-preview"),
        ("post", "/complaints/00000000-0000-0000-0000-000000000000/submissions"),
        ("get", "/complaints/00000000-0000-0000-0000-000000000000/submissions"),
        ("post", "/complaints/00000000-0000-0000-0000-000000000000/acknowledgements"),
    ]:
        assert getattr(client, method)(path).status_code == 401


def test_preview(ctx):
    r = ctx.client.get(_url(ctx, "submission-preview"))
    assert r.status_code == 200
    body = r.json()
    assert body["can_submit"] and body["blockers"] == [] and len(body["send_hash"]) == 64
    assert body["recipient"]["email"] == "office@example.org"
    assert body["recipient"]["official_source_url"] == "https://example.org/contact"
    assert [a["kind"] for a in body["attachments"]] == ["video"]
    assert body["attachments"][0]["attached"] is False


def test_full_flow_submit_replay_list_acknowledge(ctx):
    body = _body(ctx)

    first = ctx.client.post(_url(ctx, "submissions"), json=body, headers=KEY)
    assert first.status_code == 201
    s = first.json()
    assert s["status"] == "sent" and s["reference"].startswith("JA-")
    assert s["acknowledged"] is False  # sent is not acknowledged
    assert len(ctx.sender.outbox) == 1

    again = ctx.client.post(_url(ctx, "submissions"), json=body, headers=KEY)
    assert again.status_code == 200 and again.json()["id"] == s["id"]
    assert len(ctx.sender.outbox) == 1  # still one email

    ack = ctx.client.post(
        _url(ctx, "acknowledgements"),
        json={"kind": "official_acknowledged", "official_reference": "BR/2026/1"},
    )
    assert ack.status_code == 201 and ack.json()["source"] == "citizen_reported"

    listed = ctx.client.get(_url(ctx, "submissions")).json()
    assert len(listed) == 1 and listed[0]["acknowledged"] is True
    assert listed[0]["events"][0]["official_reference"] == "BR/2026/1"

    assert ctx.client.get(f"/complaints/{ctx.complaint.id}").json()["status"] == "submitted"
    # and it is locked for good
    assert ctx.client.post(_url(ctx, "reopen")).status_code == 409


def test_missing_key_or_missing_confirmation_is_refused(ctx):
    body = _body(ctx)
    assert ctx.client.post(_url(ctx, "submissions"), json=body).status_code == 422
    for bad in ({**body, "confirm": False}, {"send_hash": body["send_hash"]}, {"confirm": True}):
        assert ctx.client.post(_url(ctx, "submissions"), json=bad, headers=KEY).status_code == 422
    assert ctx.sender.outbox == []


def test_stale_hash_is_409_and_sends_nothing(ctx):
    r = ctx.client.post(
        _url(ctx, "submissions"), json={"send_hash": "0" * 64, "confirm": True}, headers=KEY
    )
    assert r.status_code == 409 and ctx.sender.outbox == []


def test_bad_idempotency_key_is_422(ctx):
    r = ctx.client.post(
        _url(ctx, "submissions"), json=_body(ctx), headers={"Idempotency-Key": "short"}
    )
    assert r.status_code == 422 and ctx.sender.outbox == []


def test_no_verified_recipient_is_503_and_sends_nothing(ctx, tmp_path, monkeypatch):
    body = _body(ctx)
    empty = tmp_path / "none.json"
    empty.write_text(json.dumps({"recipients": []}))
    s = Settings(recipients_file=str(empty))
    monkeypatch.setattr(svc, "get_settings", lambda: s)
    monkeypatch.setattr(recipients_mod, "get_settings", lambda: s)

    r = ctx.client.post(_url(ctx, "submissions"), json=body, headers=KEY)
    assert r.status_code == 503 and ctx.sender.outbox == []
    preview = ctx.client.get(_url(ctx, "submission-preview")).json()
    assert preview["blockers"] == ["no_verified_recipient"] and not preview["can_submit"]


def test_provider_failure_is_502_without_provider_details_and_replay_is_409(ctx):
    body = _body(ctx)
    app.dependency_overrides[get_email_sender] = lambda: FailingSender()

    r = ctx.client.post(_url(ctx, "submissions"), json=body, headers=KEY)
    assert r.status_code == 502
    assert "hunter2" not in r.text and "smtp_error" not in r.text
    assert r.json()["detail"]["submission_id"]

    replay = ctx.client.post(_url(ctx, "submissions"), json=body, headers=KEY)
    assert replay.status_code == 409 and "new Idempotency-Key" in replay.json()["detail"]

    # A deliberate retry with a new key works once the provider is back.
    app.dependency_overrides[get_email_sender] = lambda: ctx.sender
    retry = ctx.client.post(
        _url(ctx, "submissions"), json=body, headers={"Idempotency-Key": "key-00000002"}
    )
    assert retry.status_code == 201 and len(ctx.sender.outbox) == 1
    listed = ctx.client.get(_url(ctx, "submissions")).json()
    assert [s["status"] for s in listed] == ["failed", "sent"]


def test_acknowledgement_before_sending_is_409(ctx):
    r = ctx.client.post(_url(ctx, "acknowledgements"), json={"kind": "official_acknowledged"})
    assert r.status_code == 409


def test_citizens_cannot_report_delivery_events(ctx):
    ctx.client.post(_url(ctx, "submissions"), json=_body(ctx), headers=KEY)
    r = ctx.client.post(_url(ctx, "acknowledgements"), json={"kind": "delivered"})
    assert r.status_code == 422


def test_another_users_complaint_is_404_everywhere(ctx):
    body = _body(ctx)
    other = User()
    ctx.db.add(other)
    ctx.db.commit()
    ctx.current["id"] = other.id
    assert ctx.client.get(_url(ctx, "submission-preview")).status_code == 404
    assert ctx.client.post(_url(ctx, "submissions"), json=body, headers=KEY).status_code == 404
    assert ctx.client.get(_url(ctx, "submissions")).status_code == 404
    r = ctx.client.post(_url(ctx, "acknowledgements"), json={"kind": "official_reply"})
    assert r.status_code == 404
    assert ctx.sender.outbox == []


# ---------- choosing the sender ----------


def test_console_email_sender_works_in_development_only(monkeypatch):
    monkeypatch.setattr(deps, "get_settings", lambda: Settings(app_env="development"))
    assert isinstance(deps.get_email_sender(), ConsoleEmailSender)
    monkeypatch.setattr(deps, "get_settings", lambda: Settings(app_env="production"))
    with pytest.raises(deps.HTTPException) as err:
        deps.get_email_sender()
    assert err.value.status_code == 503


def test_smtp_sender_needs_host_and_from_address(monkeypatch):
    def use(**kw):
        monkeypatch.setattr(deps, "get_settings", lambda: Settings(app_env="production", **kw))

    use(email_sender="smtp")
    with pytest.raises(deps.HTTPException):
        deps.get_email_sender()
    use(email_sender="smtp", smtp_host="smtp.example.org")  # no from address
    with pytest.raises(deps.HTTPException):
        deps.get_email_sender()
    use(email_sender="smtp", smtp_host="smtp.example.org", email_from="c@janawaz.test")
    assert isinstance(deps.get_email_sender(), SmtpEmailSender)
