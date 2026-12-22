import io
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app.core.config import Settings
from app.models import AuditEvent, MediaAsset, User
from app.services import media as svc
from app.services.complaints import create_draft_complaint
from app.services.storage import LocalDiskStorage

MP4 = b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 64
MP4_B = b"\x00\x00\x00\x18ftypisom" + b"\x01" * 64
OGG = b"OggS" + b"\x00" * 64
PDF = b"%PDF-1.7\n" + b"x" * 64
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


@pytest.fixture
def storage(tmp_path):
    return LocalDiskStorage(tmp_path / "media")


@pytest.fixture(autouse=True)
def small_limits(monkeypatch):
    monkeypatch.setattr(
        svc,
        "get_settings",
        lambda: Settings(
            max_video_bytes=1000,
            max_audio_bytes=1000,
            max_document_bytes=1000,
            max_videos_per_complaint=2,
            max_audio_per_complaint=1,
            max_documents_per_complaint=1,
        ),
    )


def _user(db) -> User:
    u = User()
    db.add(u)
    db.commit()
    return u


def _setup(db):
    user = _user(db)
    complaint = create_draft_complaint(db, user_id=user.id)
    return user, complaint


def _now():
    return datetime.now(UTC)


def _add(db, storage, user, complaint, kind, data, **kw):
    if kind == "video":
        kw.setdefault("client_captured_at", _now())
    return svc.add_media(
        db,
        storage,
        user_id=user.id,
        complaint_id=complaint.id,
        kind=kind,
        stream=io.BytesIO(data),
        **kw,
    )


def _files(storage):
    return [p for p in storage.root.rglob("*") if p.is_file()]


def test_sniff_formats():
    assert svc.sniff_format(MP4) == "mp4"
    assert svc.sniff_format(b"\x00\x00\x00\x14ftypqt  " + b"\0" * 8) == "quicktime"
    assert svc.sniff_format(b"\x1a\x45\xdf\xa3" + b"\0" * 8) == "webm"
    assert svc.sniff_format(OGG) == "ogg"
    assert svc.sniff_format(b"ID3\x04" + b"\0" * 8) == "mp3"
    assert svc.sniff_format(b"RIFF\0\0\0\0WAVEfmt ") == "wav"
    assert svc.sniff_format(PDF) == "pdf"
    assert svc.sniff_format(PNG) == "png"
    assert svc.sniff_format(b"\xff\xd8\xff\xe0" + b"\0" * 8) == "jpeg"
    assert svc.sniff_format(b"MZ\x90\x00 not media") is None


def test_upload_video_stores_file_and_metadata(db, storage):
    user, complaint = _setup(db)
    asset = _add(db, storage, user, complaint, "video", MP4)
    assert asset.content_type == "video/mp4"
    assert asset.size_bytes == len(MP4)
    assert len(asset.sha256) == 64
    assert b"".join(storage.read(asset.storage_key)) == MP4
    event = db.scalar(select(AuditEvent).where(AuditEvent.action == "media.uploaded"))
    assert event.event_metadata["kind"] == "video"
    assert "sha256" not in event.event_metadata and "filename" not in event.event_metadata


def test_content_type_comes_from_bytes_not_client(db, storage):
    user, complaint = _setup(db)
    with pytest.raises(svc.UnsupportedMedia):
        _add(db, storage, user, complaint, "video", PDF)  # a PDF is not a video
    with pytest.raises(svc.UnsupportedMedia):
        _add(db, storage, user, complaint, "document", b"MZ\x90\x00 an executable" + b"\0" * 40)
    assert _files(storage) == []
    assert db.scalar(select(MediaAsset)) is None


def test_empty_file_rejected(db, storage):
    user, complaint = _setup(db)
    with pytest.raises(svc.InvalidMedia):
        _add(db, storage, user, complaint, "document", b"")
    assert _files(storage) == []


def test_too_large_rejected_and_nothing_left_behind(db, storage):
    user, complaint = _setup(db)
    with pytest.raises(svc.MediaTooLarge):
        _add(db, storage, user, complaint, "document", PDF + b"x" * 2000)
    assert _files(storage) == []
    assert db.scalar(select(MediaAsset)) is None


def test_per_complaint_limit(db, storage):
    user, complaint = _setup(db)
    _add(db, storage, user, complaint, "document", PDF)
    with pytest.raises(svc.MediaLimitReached):
        _add(db, storage, user, complaint, "document", PNG)


def test_video_needs_capture_time_after_complaint_started(db, storage):
    user, complaint = _setup(db)
    with pytest.raises(svc.InvalidMedia):
        _add(db, storage, user, complaint, "video", MP4, client_captured_at=None)
    old = _now() - timedelta(days=1)
    with pytest.raises(svc.InvalidMedia):  # recorded before the complaint existed
        _add(db, storage, user, complaint, "video", MP4, client_captured_at=old)
    future = _now() + timedelta(hours=1)
    with pytest.raises(svc.InvalidMedia):
        _add(db, storage, user, complaint, "video", MP4, client_captured_at=future)
    assert _files(storage) == []


def test_same_video_cannot_be_reused_on_another_complaint(db, storage):
    user, c1 = _setup(db)
    c2 = create_draft_complaint(db, user_id=user.id)
    _add(db, storage, user, c1, "video", MP4)
    with pytest.raises(svc.DuplicateEvidence):
        _add(db, storage, user, c2, "video", MP4)
    _add(db, storage, user, c2, "video", MP4_B)  # a different recording is fine
    assert len(_files(storage)) == 2  # the rejected duplicate left no file


def test_other_users_complaint_looks_like_it_does_not_exist(db, storage):
    owner, complaint = _setup(db)
    other = _user(db)
    with pytest.raises(svc.ComplaintNotFound):
        _add(db, storage, other, complaint, "document", PDF)
    with pytest.raises(svc.ComplaintNotFound):
        svc.list_media(db, user_id=other.id, complaint_id=complaint.id)
    asset = _add(db, storage, owner, complaint, "document", PDF)
    with pytest.raises(svc.MediaNotFound):
        svc.get_own_media(db, user_id=other.id, media_id=asset.id)
    with pytest.raises(svc.MediaNotFound):
        svc.delete_media(db, storage, user_id=other.id, media_id=asset.id)


def test_delete_removes_row_and_file(db, storage):
    user, complaint = _setup(db)
    asset = _add(db, storage, user, complaint, "document", PDF)
    svc.delete_media(db, storage, user_id=user.id, media_id=asset.id)
    assert db.scalar(select(MediaAsset)) is None
    assert _files(storage) == []
    assert db.scalar(select(AuditEvent).where(AuditEvent.action == "media.deleted"))


def test_video_can_never_be_deleted_even_in_draft(db, storage):
    user, complaint = _setup(db)
    asset = _add(db, storage, user, complaint, "video", MP4)
    with pytest.raises(svc.VideoCannotBeDeleted):
        svc.delete_media(db, storage, user_id=user.id, media_id=asset.id)
    assert db.scalar(select(MediaAsset).where(MediaAsset.id == asset.id)) is not None
    assert len(_files(storage)) == 1
    assert db.scalar(select(AuditEvent).where(AuditEvent.action == "media.deleted")) is None


def test_evidence_locked_after_draft(db, storage):
    user, complaint = _setup(db)
    asset = _add(db, storage, user, complaint, "document", PDF)
    # The database only allows 'draft' today, so simulate a later status in memory only.
    with db.no_autoflush:
        complaint.status = "submitted"
        with pytest.raises(svc.ComplaintLocked):
            _add(db, storage, user, complaint, "audio", OGG)
        with pytest.raises(svc.ComplaintLocked):
            svc.delete_media(db, storage, user_id=user.id, media_id=asset.id)
    db.rollback()


def test_assisted_alternative_flow(db, storage):
    user, complaint = _setup(db)
    summary = svc.evidence_summary(db, user_id=user.id, complaint_id=complaint.id)
    assert summary["evidence_requirement_met"] is False

    with pytest.raises(svc.InvalidMedia):
        svc.request_evidence_exception(db, user_id=user.id, complaint_id=complaint.id, reason="no")
    exc = svc.request_evidence_exception(
        db, user_id=user.id, complaint_id=complaint.id, reason="My phone camera is broken."
    )
    assert exc.status == "pending_review"
    with pytest.raises(svc.EvidenceConflict):  # only one request per complaint
        svc.request_evidence_exception(
            db, user_id=user.id, complaint_id=complaint.id, reason="My phone camera is broken."
        )
    summary = svc.evidence_summary(db, user_id=user.id, complaint_id=complaint.id)
    assert summary["assisted_alternative_status"] == "pending_review"
    assert summary["evidence_requirement_met"] is False  # not until a human approves

    exc.status = "approved"  # reviewer actions arrive in a later phase
    db.commit()
    summary = svc.evidence_summary(db, user_id=user.id, complaint_id=complaint.id)
    assert summary["evidence_requirement_met"] is True

    event = db.scalar(select(AuditEvent).where(AuditEvent.action == "evidence_exception.requested"))
    assert "reason" not in event.event_metadata


def test_exception_refused_when_video_exists(db, storage):
    user, complaint = _setup(db)
    _add(db, storage, user, complaint, "video", MP4)
    with pytest.raises(svc.EvidenceConflict):
        svc.request_evidence_exception(
            db, user_id=user.id, complaint_id=complaint.id, reason="Camera is broken, sorry."
        )
    summary = svc.evidence_summary(db, user_id=user.id, complaint_id=complaint.id)
    assert summary["video_count"] == 1
    assert summary["evidence_requirement_met"] is True


@pytest.mark.parametrize(("approve", "status"), [(True, "approved"), (False, "rejected")])
def test_reviewer_decides_assisted_request_once(db, approve, status):
    user, complaint = _setup(db)
    exc = svc.request_evidence_exception(
        db, user_id=user.id, complaint_id=complaint.id, reason="My phone camera is broken."
    )
    assert [e.id for e in svc.pending_evidence_exceptions(db)] == [exc.id]

    with pytest.raises(svc.InvalidMedia):
        svc.decide_evidence_exception(db, exception_id=exc.id, approve=approve, reviewer="  ")
    svc.decide_evidence_exception(db, exception_id=exc.id, approve=approve, reviewer="Asha")

    summary = svc.evidence_summary(db, user_id=user.id, complaint_id=complaint.id)
    assert summary["assisted_alternative_status"] == status
    assert summary["evidence_requirement_met"] is approve
    assert svc.pending_evidence_exceptions(db) == []
    with pytest.raises(svc.EvidenceConflict):  # a decision is final
        svc.decide_evidence_exception(db, exception_id=exc.id, approve=True, reviewer="Asha")
    event = db.scalar(select(AuditEvent).where(AuditEvent.action == f"evidence_exception.{status}"))
    assert event.event_metadata["reviewer"] == "Asha"
