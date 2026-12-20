import uuid
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from app.api.deps import get_current_user_id, get_storage
from app.core.config import Settings
from app.db.session import get_db
from app.main import app
from app.models import User
from app.services import media as svc
from app.services.complaints import create_draft_complaint
from app.services.storage import LocalDiskStorage

MP4 = b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 64
PDF = b"%PDF-1.7\n" + b"x" * 64


@pytest.fixture
def ctx(db, tmp_path, monkeypatch):
    monkeypatch.setattr(
        svc, "get_settings", lambda: Settings(max_document_bytes=500, max_video_bytes=500)
    )
    user = User()
    db.add(user)
    db.commit()
    complaint = create_draft_complaint(db, user_id=user.id)
    current = {"id": user.id}
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_storage] = lambda: LocalDiskStorage(tmp_path / "media")
    app.dependency_overrides[get_current_user_id] = lambda: current["id"]
    yield TestClient(app), user, complaint, current, db
    app.dependency_overrides.clear()


def _upload(client, complaint, kind, data, **extra):
    return client.post(
        f"/complaints/{complaint.id}/media",
        data={"kind": kind, **extra},
        files={"file": ("whatever.bin", data, "application/octet-stream")},
    )


def test_endpoints_refuse_requests_without_a_login():
    # No overrides and no Authorization header: 401.
    client = TestClient(app)
    cid = uuid.uuid4()
    assert client.get(f"/complaints/{cid}/media").status_code == 401
    assert client.get(f"/complaints/{cid}/evidence").status_code == 401
    assert client.delete(f"/media/{cid}").status_code == 401
    assert client.get(f"/media/{cid}/content").status_code == 401
    r = client.post(
        f"/complaints/{cid}/media", data={"kind": "document"}, files={"file": ("a", b"x")}
    )
    assert r.status_code == 401


def test_upload_list_download_delete(ctx):
    client, _, complaint, _, _ = ctx
    r = _upload(client, complaint, "document", PDF)
    assert r.status_code == 201
    body = r.json()
    assert body["content_type"] == "application/pdf"
    assert "storage_key" not in body and "sha256" not in body

    assert [m["id"] for m in client.get(f"/complaints/{complaint.id}/media").json()] == [body["id"]]

    dl = client.get(f"/media/{body['id']}/content")
    assert dl.status_code == 200 and dl.content == PDF
    assert dl.headers["content-type"] == "application/pdf"
    assert dl.headers["content-disposition"].startswith("attachment")
    assert dl.headers["x-content-type-options"] == "nosniff"

    assert client.delete(f"/media/{body['id']}").status_code == 204
    assert client.get(f"/media/{body['id']}/content").status_code == 404


def test_error_codes(ctx):
    client, _, complaint, _, _ = ctx
    assert _upload(client, complaint, "document", b"MZ not allowed" + b"\0" * 20).status_code == 415
    assert _upload(client, complaint, "document", PDF + b"x" * 600).status_code == 413
    assert _upload(client, complaint, "document", b"").status_code == 422
    assert _upload(client, complaint, "video", MP4).status_code == 422  # no capture time
    assert _upload(client, complaint, "image", PDF).status_code == 422  # unknown kind
    now = datetime.now(UTC).isoformat()
    assert _upload(client, complaint, "video", MP4, client_captured_at=now).status_code == 201
    assert _upload(client, complaint, "video", MP4, client_captured_at=now).status_code == 409


def test_video_delete_is_refused(ctx):
    client, _, complaint, _, _ = ctx
    now = datetime.now(UTC).isoformat()
    r = _upload(client, complaint, "video", MP4, client_captured_at=now)
    assert r.status_code == 201
    vid = r.json()["id"]
    assert client.delete(f"/media/{vid}").status_code == 403
    assert client.get(f"/media/{vid}/content").status_code == 200


def test_other_user_gets_404_everywhere(ctx):
    client, _, complaint, current, db = ctx
    media_id = _upload(client, complaint, "document", PDF).json()["id"]
    other = User()
    db.add(other)
    db.commit()
    current["id"] = other.id
    assert client.get(f"/complaints/{complaint.id}/media").status_code == 404
    assert client.get(f"/complaints/{complaint.id}/evidence").status_code == 404
    assert _upload(client, complaint, "document", PDF).status_code == 404
    assert client.get(f"/media/{media_id}/content").status_code == 404
    assert client.delete(f"/media/{media_id}").status_code == 404
    r = client.post(
        f"/complaints/{complaint.id}/evidence-exception", json={"reason": "Camera is broken."}
    )
    assert r.status_code == 404


def test_assisted_alternative_and_summary(ctx):
    client, _, complaint, _, _ = ctx
    r = client.post(
        f"/complaints/{complaint.id}/evidence-exception", json={"reason": "Camera is broken."}
    )
    assert r.status_code == 201 and r.json()["status"] == "pending_review"
    again = client.post(
        f"/complaints/{complaint.id}/evidence-exception", json={"reason": "Camera is broken."}
    )
    assert again.status_code == 409
    summary = client.get(f"/complaints/{complaint.id}/evidence").json()
    assert summary == {
        "video_count": 0,
        "audio_count": 0,
        "document_count": 0,
        "assisted_alternative_status": "pending_review",
        "evidence_requirement_met": False,
    }
