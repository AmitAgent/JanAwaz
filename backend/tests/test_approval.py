import io
import uuid
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.api.deps import get_ai_provider, get_current_user_id, get_storage
from app.db.session import get_db
from app.main import app
from app.models import AuditEvent, Complaint, EvidenceException, User
from app.services import approval
from app.services import complaints as complaints_svc
from app.services import media as media_svc
from app.services.ai.fake import FakeProvider
from app.services.complaints import create_draft_complaint
from app.services.connections import link_connection
from app.services.storage import LocalDiskStorage

MP4 = b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 64
MP4_B = b"\x00\x00\x00\x18ftypisom" + b"\x01" * 64
PDF = b"%PDF-1.7\n" + b"x" * 64
SECRET = "The line to our house 4455 sparks every evening, call 9876500000"


@pytest.fixture
def storage(tmp_path):
    return LocalDiskStorage(tmp_path / "media")


def _user(db) -> User:
    u = User()
    db.add(u)
    db.commit()
    return u


def _video(db, storage, user, complaint, data=MP4):
    return media_svc.add_media(
        db,
        storage,
        user_id=user.id,
        complaint_id=complaint.id,
        kind="video",
        stream=io.BytesIO(data),
        client_captured_at=datetime.now(UTC),
    )


def _ready(db, storage, user=None, data=MP4):
    """A draft that meets every approval requirement."""
    user = user or _user(db)
    conn = link_connection(db, user_id=user.id, discom="SBPDCL", ca_number="AB12345")
    complaint = create_draft_complaint(
        db,
        user_id=user.id,
        connection_id=conn.id,
        category="no_power",
        title="No power since morning",
        description=SECRET,
    )
    _video(db, storage, user, complaint, data)
    return user, complaint


def _hash(db, user, complaint) -> str:
    return approval.review(db, user_id=user.id, complaint_id=complaint.id).review_hash


# ---------- review: what is missing ----------


def test_empty_draft_lists_everything_missing(db):
    user = _user(db)
    complaint = create_draft_complaint(db, user_id=user.id)
    r = approval.review(db, user_id=user.id, complaint_id=complaint.id)
    assert not r.ready
    assert r.missing == ["connection", "category", "title", "description", "evidence"]


def test_ready_draft_has_nothing_missing(db, storage):
    user, complaint = _ready(db, storage)
    r = approval.review(db, user_id=user.id, complaint_id=complaint.id)
    assert r.ready and r.missing == []
    assert len(r.review_hash) == 64
    assert r.connection.ca_number_normalized == "AB12345"
    assert [m.kind for m in r.media] == ["video"]


def test_too_short_text_and_unknown_category_count_as_missing(db, storage):
    user, complaint = _ready(db, storage)
    complaint.title = "  hi  "
    complaint.description = "too short"
    complaint.category = "not_a_category"  # only reachable by writing to the DB directly
    db.commit()
    r = approval.review(db, user_id=user.id, complaint_id=complaint.id)
    assert r.missing == ["category", "title", "description"]


def test_a_document_alone_is_not_evidence(db, storage):
    user, complaint = _ready(db, storage)
    # Citizens cannot delete videos any more, so drop the row directly to set up the case.
    for m in media_svc.list_media(db, user_id=user.id, complaint_id=complaint.id):
        db.delete(m)
    db.commit()
    media_svc.add_media(
        db,
        storage,
        user_id=user.id,
        complaint_id=complaint.id,
        kind="document",
        stream=io.BytesIO(PDF),
    )
    r = approval.review(db, user_id=user.id, complaint_id=complaint.id)
    assert r.missing == ["evidence"]


def test_assisted_alternative_must_be_approved_by_a_reviewer(db, storage):
    user = _user(db)
    conn = link_connection(db, user_id=user.id, discom="NBPDCL", ca_number="ZZ99999")
    complaint = create_draft_complaint(
        db,
        user_id=user.id,
        connection_id=conn.id,
        category="meter",
        title="Meter is not working",
        description="The meter display has been blank for three days now.",
    )
    media_svc.request_evidence_exception(
        db, user_id=user.id, complaint_id=complaint.id, reason="I have no phone that can film"
    )
    assert approval.review(db, user_id=user.id, complaint_id=complaint.id).missing == ["evidence"]

    before = _hash(db, user, complaint)
    exc = db.scalar(select(EvidenceException))
    exc.status = "approved"  # what a future reviewer action will do
    db.commit()
    r = approval.review(db, user_id=user.id, complaint_id=complaint.id)
    assert r.ready
    # The reviewer's decision is a condition, not part of what the citizen wrote.
    assert r.review_hash == before


# ---------- approve ----------


def test_approve_records_proof_and_audit_without_text(db, storage):
    user, complaint = _ready(db, storage)
    h = _hash(db, user, complaint)

    done = approval.approve(db, user_id=user.id, complaint_id=complaint.id, review_hash=h)

    assert done.status == "approved"
    assert done.approved_at is not None
    assert done.approved_hash == h
    event = db.scalar(select(AuditEvent).where(AuditEvent.action == "complaint.approved"))
    assert event.actor_user_id == user.id
    assert event.event_metadata == {"review_hash": h}
    assert SECRET not in str(event.event_metadata)


def test_wrong_hash_approves_nothing(db, storage):
    user, complaint = _ready(db, storage)
    with pytest.raises(approval.ReviewChanged):
        approval.approve(db, user_id=user.id, complaint_id=complaint.id, review_hash="0" * 64)
    db.refresh(complaint)
    assert complaint.status == "draft" and complaint.approved_at is None
    assert db.scalar(select(AuditEvent).where(AuditEvent.action == "complaint.approved")) is None


@pytest.mark.parametrize(
    "change",
    [
        lambda db, st, u, c: complaints_svc.update_draft_complaint(
            db, user_id=u.id, complaint_id=c.id, changes={"title": "A different title"}
        ),
        lambda db, st, u, c: complaints_svc.update_draft_complaint(
            db, user_id=u.id, complaint_id=c.id, changes={"category": "billing"}
        ),
        lambda db, st, u, c: complaints_svc.update_draft_complaint(
            db, user_id=u.id, complaint_id=c.id, changes={"description": "Changed words " * 3}
        ),
        lambda db, st, u, c: _video(db, st, u, c, MP4_B),
        lambda db, st, u, c: media_svc.add_media(
            db, st, user_id=u.id, complaint_id=c.id, kind="document", stream=io.BytesIO(PDF)
        ),
    ],
    ids=["title", "category", "description", "second_video", "document"],
)
def test_anything_changed_after_review_invalidates_the_approval(db, storage, change):
    user, complaint = _ready(db, storage)
    stale = _hash(db, user, complaint)
    change(db, storage, user, complaint)

    with pytest.raises(approval.ReviewChanged):
        approval.approve(db, user_id=user.id, complaint_id=complaint.id, review_hash=stale)
    db.refresh(complaint)
    assert complaint.status == "draft"

    fresh = _hash(db, user, complaint)
    assert fresh != stale
    approval.approve(db, user_id=user.id, complaint_id=complaint.id, review_hash=fresh)


def test_not_ready_is_refused_even_with_the_right_hash(db):
    user = _user(db)
    complaint = create_draft_complaint(db, user_id=user.id, title="Only a title")
    h = _hash(db, user, complaint)
    with pytest.raises(approval.NotReady) as err:
        approval.approve(db, user_id=user.id, complaint_id=complaint.id, review_hash=h)
    assert "evidence" in err.value.missing and "connection" in err.value.missing


def test_cannot_approve_twice(db, storage):
    user, complaint = _ready(db, storage)
    h = _hash(db, user, complaint)
    approval.approve(db, user_id=user.id, complaint_id=complaint.id, review_hash=h)
    with pytest.raises(approval.NotADraft):
        approval.approve(db, user_id=user.id, complaint_id=complaint.id, review_hash=h)


def test_other_users_complaint_looks_missing_everywhere(db, storage):
    _, complaint = _ready(db, storage)
    mallory = _user(db)
    with pytest.raises(approval.ComplaintNotFound):
        approval.review(db, user_id=mallory.id, complaint_id=complaint.id)
    with pytest.raises(approval.ComplaintNotFound):
        approval.approve(db, user_id=mallory.id, complaint_id=complaint.id, review_hash="0" * 64)
    with pytest.raises(approval.ComplaintNotFound):
        approval.reopen(db, user_id=mallory.id, complaint_id=complaint.id)


# ---------- locked after approval ----------


def test_approved_complaint_is_locked(db, storage):
    user, complaint = _ready(db, storage)
    asset = media_svc.list_media(db, user_id=user.id, complaint_id=complaint.id)[0]
    approval.approve(
        db, user_id=user.id, complaint_id=complaint.id, review_hash=_hash(db, user, complaint)
    )

    with pytest.raises(complaints_svc.ComplaintNotEditable):
        complaints_svc.update_draft_complaint(
            db, user_id=user.id, complaint_id=complaint.id, changes={"title": "Sneaky edit"}
        )
    with pytest.raises(media_svc.ComplaintLocked):
        _video(db, storage, user, complaint, MP4_B)
    with pytest.raises(media_svc.VideoCannotBeDeleted):
        media_svc.delete_media(db, storage, user_id=user.id, media_id=asset.id)
    with pytest.raises(media_svc.ComplaintLocked):
        media_svc.request_evidence_exception(
            db, user_id=user.id, complaint_id=complaint.id, reason="a long enough reason"
        )
    db.refresh(complaint)
    assert complaint.title == "No power since morning"


# ---------- reopen ----------


def test_reopen_clears_the_approval_and_allows_edits(db, storage):
    user, complaint = _ready(db, storage)
    first = _hash(db, user, complaint)
    approval.approve(db, user_id=user.id, complaint_id=complaint.id, review_hash=first)

    reopened = approval.reopen(db, user_id=user.id, complaint_id=complaint.id)
    assert reopened.status == "draft"
    assert reopened.approved_at is None and reopened.approved_hash is None

    complaints_svc.update_draft_complaint(
        db, user_id=user.id, complaint_id=complaint.id, changes={"title": "Power still out"}
    )
    # The old approval is gone and cannot be reused for the edited text.
    with pytest.raises(approval.ReviewChanged):
        approval.approve(db, user_id=user.id, complaint_id=complaint.id, review_hash=first)
    approval.approve(
        db, user_id=user.id, complaint_id=complaint.id, review_hash=_hash(db, user, complaint)
    )
    actions = [e.action for e in db.scalars(select(AuditEvent).order_by(AuditEvent.created_at))]
    assert actions.count("complaint.approved") == 2
    assert actions.count("complaint.reopened") == 1


def test_only_approved_complaints_can_be_reopened(db, storage):
    user, complaint = _ready(db, storage)
    with pytest.raises(approval.NotApproved):
        approval.reopen(db, user_id=user.id, complaint_id=complaint.id)


# ---------- database rules ----------


def test_database_refuses_approved_without_proof_and_unknown_status(db):
    user = _user(db)
    complaint = create_draft_complaint(db, user_id=user.id)
    complaint.status = "approved"
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()
    db.get(Complaint, complaint.id).status = "submitted"  # Phase 6 will add this status
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()


# ---------- API ----------


@pytest.fixture
def api(db, storage):
    user, complaint = _ready(db, storage)
    current = {"id": user.id}
    provider = FakeProvider()
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_storage] = lambda: storage
    app.dependency_overrides[get_current_user_id] = lambda: current["id"]
    app.dependency_overrides[get_ai_provider] = lambda: provider
    yield TestClient(app), user, complaint, current, db
    app.dependency_overrides.clear()


def test_endpoints_need_a_login():
    client = TestClient(app)
    cid = uuid.uuid4()
    assert client.get(f"/complaints/{cid}/review").status_code == 401
    body = {"review_hash": "0" * 64, "confirm": True}
    assert client.post(f"/complaints/{cid}/approve", json=body).status_code == 401
    assert client.post(f"/complaints/{cid}/reopen").status_code == 401


def test_full_flow_review_approve_locked_reopen(api):
    client, _, complaint, _, _ = api
    url = f"/complaints/{complaint.id}"

    review = client.get(f"{url}/review")
    assert review.status_code == 200
    body = review.json()
    assert body["ready"] is True and body["missing"] == []
    assert body["connection"] == {"discom": "SBPDCL", "ca_number": "AB12345"}
    assert body["media"][0]["kind"] == "video"
    assert body["evidence"]["evidence_requirement_met"] is True
    assert body["complaint"]["status"] == "draft"

    done = client.post(f"{url}/approve", json={"review_hash": body["review_hash"], "confirm": True})
    assert done.status_code == 200
    assert done.json()["status"] == "approved" and done.json()["approved_at"]

    assert client.patch(url, json={"title": "Edited after approval"}).status_code == 409
    assert client.get(url).json()["status"] == "approved"

    again = client.post(
        f"{url}/approve", json={"review_hash": body["review_hash"], "confirm": True}
    )
    assert again.status_code == 409

    reopened = client.post(f"{url}/reopen")
    assert reopened.status_code == 200
    assert reopened.json()["status"] == "draft" and reopened.json()["approved_at"] is None
    assert client.post(f"{url}/reopen").status_code == 409
    assert client.patch(url, json={"title": "Edited after reopening"}).status_code == 200


def test_approval_needs_an_explicit_confirm(api):
    client, _, complaint, _, _ = api
    h = client.get(f"/complaints/{complaint.id}/review").json()["review_hash"]
    url = f"/complaints/{complaint.id}/approve"
    assert client.post(url, json={"review_hash": h}).status_code == 422
    assert client.post(url, json={"review_hash": h, "confirm": False}).status_code == 422
    assert client.post(url, json={"confirm": True}).status_code == 422
    assert client.post(url, json={"review_hash": "short", "confirm": True}).status_code == 422
    assert client.post(url, json={"review_hash": h, "confirm": "yes"}).status_code == 422
    assert client.get(f"/complaints/{complaint.id}").json()["status"] == "draft"


def test_not_ready_is_422_with_the_missing_list(api):
    client, user, _, _, db = api
    bare = create_draft_complaint(db, user_id=user.id, title="Just a title")
    h = client.get(f"/complaints/{bare.id}/review").json()
    assert h["ready"] is False and h["missing"] == [
        "connection",
        "category",
        "description",
        "evidence",
    ]
    r = client.post(
        f"/complaints/{bare.id}/approve", json={"review_hash": h["review_hash"], "confirm": True}
    )
    assert r.status_code == 422
    assert r.json()["detail"]["missing"] == h["missing"]


def test_changed_after_review_is_409(api):
    client, _, complaint, _, _ = api
    url = f"/complaints/{complaint.id}"
    stale = client.get(f"{url}/review").json()["review_hash"]
    client.patch(url, json={"title": "Reworded title"})
    r = client.post(f"{url}/approve", json={"review_hash": stale, "confirm": True})
    assert r.status_code == 409
    assert client.get(url).json()["status"] == "draft"


def test_someone_elses_complaint_is_404(api):
    client, _, complaint, current, db = api
    current["id"] = _user(db).id
    url = f"/complaints/{complaint.id}"
    assert client.get(f"{url}/review").status_code == 404
    body = {"review_hash": "0" * 64, "confirm": True}
    assert client.post(f"{url}/approve", json=body).status_code == 404
    assert client.post(f"{url}/reopen").status_code == 404


def test_ai_never_changes_status_or_approves(api):
    client, _, complaint, _, db = api
    url = f"/complaints/{complaint.id}"

    r = client.post(f"{url}/ai/draft", json={"text": "No power in our street since morning"})
    assert r.status_code == 200
    db.refresh(complaint)
    assert complaint.status == "draft" and complaint.approved_at is None

    h = client.get(f"{url}/review").json()["review_hash"]
    client.post(f"{url}/approve", json={"review_hash": h, "confirm": True})
    before = (complaint.title, complaint.description)
    r = client.post(f"{url}/ai/draft", json={"text": "Completely different text"})
    assert r.status_code == 200
    db.refresh(complaint)
    assert complaint.status == "approved"
    assert (complaint.title, complaint.description) == before
