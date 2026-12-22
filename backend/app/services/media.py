import hashlib
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import BinaryIO

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import Complaint, EvidenceException, MediaAsset
from app.services.audit import record_audit_event
from app.services.storage import CHUNK_SIZE, MediaStorage

CLOCK_SKEW = timedelta(minutes=5)

# What each kind accepts: sniffed format -> stored content type.
ALLOWED: dict[str, dict[str, str]] = {
    "video": {"mp4": "video/mp4", "quicktime": "video/quicktime", "webm": "video/webm"},
    "audio": {
        "webm": "audio/webm",
        "ogg": "audio/ogg",
        "mp3": "audio/mpeg",
        "wav": "audio/wav",
        "mp4": "audio/mp4",
    },
    "document": {"pdf": "application/pdf", "jpeg": "image/jpeg", "png": "image/png"},
}


class MediaError(Exception):
    """Base class for media problems the API maps to HTTP errors."""


class ComplaintNotFound(MediaError):
    """No such complaint for this user. Also used for other users' complaints (no leaking)."""


class MediaNotFound(MediaError):
    pass


class ComplaintLocked(MediaError):
    """Evidence can only change while the complaint is a draft."""


class UnsupportedMedia(MediaError):
    """The file's real format is not allowed for this kind."""


class InvalidMedia(MediaError):
    """Empty file, or a missing/implausible capture time."""


class MediaTooLarge(MediaError):
    pass


class MediaLimitReached(MediaError):
    pass


class VideoCannotBeDeleted(MediaError):
    """Video is kept as proof for the system; the citizen cannot remove it."""


class DuplicateEvidence(MediaError):
    """This video was already used as evidence."""


class StorageQuotaReached(MediaError):
    """The person's evidence files already use the maximum total space."""


class EvidenceConflict(MediaError):
    pass


def sniff_format(head: bytes) -> str | None:
    """Identify a file by its first bytes. The client's declared type is never trusted."""
    if head[4:8] == b"ftyp":
        return "quicktime" if head[8:12] == b"qt  " else "mp4"
    if head[:4] == b"\x1a\x45\xdf\xa3":
        return "webm"
    if head[:4] == b"OggS":
        return "ogg"
    if head[:3] == b"ID3" or (len(head) > 1 and head[0] == 0xFF and head[1] & 0xE0 == 0xE0):
        return "mp3"
    if head[:4] == b"RIFF" and head[8:12] == b"WAVE":
        return "wav"
    if head[:5] == b"%PDF-":
        return "pdf"
    if head[:3] == b"\xff\xd8\xff":
        return "jpeg"
    if head[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    return None


def _limits(kind: str) -> tuple[int, int]:
    s = get_settings()
    return {
        "video": (s.max_video_bytes, s.max_videos_per_complaint),
        "audio": (s.max_audio_bytes, s.max_audio_per_complaint),
        "document": (s.max_document_bytes, s.max_documents_per_complaint),
    }[kind]


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def _own_complaint(
    db: Session, *, user_id: uuid.UUID, complaint_id: uuid.UUID, must_be_draft: bool
) -> Complaint:
    complaint = db.scalar(
        select(Complaint).where(Complaint.id == complaint_id, Complaint.user_id == user_id)
    )
    if complaint is None:
        raise ComplaintNotFound("Complaint not found")
    if must_be_draft and complaint.status != "draft":
        raise ComplaintLocked("Evidence can only be changed while the complaint is a draft")
    return complaint


def _count(db: Session, complaint_id: uuid.UUID, kind: str) -> int:
    return db.scalar(
        select(func.count())
        .select_from(MediaAsset)
        .where(MediaAsset.complaint_id == complaint_id, MediaAsset.kind == kind)
    )


def _check_capture_time(complaint: Complaint, captured_at: datetime | None) -> datetime:
    """A fresh video must say it was recorded after this complaint was started."""
    if captured_at is None:
        raise InvalidMedia("A video needs the time it was recorded (client_captured_at)")
    captured = _aware(captured_at)
    if captured < _aware(complaint.created_at):
        raise InvalidMedia("This video was recorded before the complaint was started")
    if captured > datetime.now(UTC) + CLOCK_SKEW:
        raise InvalidMedia("The recording time is in the future")
    return captured


def add_media(
    db: Session,
    storage: MediaStorage,
    *,
    user_id: uuid.UUID,
    complaint_id: uuid.UUID,
    kind: str,
    stream: BinaryIO,
    client_captured_at: datetime | None = None,
) -> MediaAsset:
    """Validate, store and record one file on the user's own draft complaint."""
    complaint = _own_complaint(db, user_id=user_id, complaint_id=complaint_id, must_be_draft=True)
    max_bytes, max_count = _limits(kind)
    if _count(db, complaint.id, kind) >= max_count:
        raise MediaLimitReached(f"At most {max_count} {kind} files per complaint")
    captured = _check_capture_time(complaint, client_captured_at) if kind == "video" else None
    quota = get_settings().max_media_bytes_per_user
    used = db.scalar(
        select(func.coalesce(func.sum(MediaAsset.size_bytes), 0)).where(
            MediaAsset.user_id == user_id
        )
    )
    if used >= quota:
        raise StorageQuotaReached("You have reached the storage limit for evidence files")

    digest = hashlib.sha256()
    seen = {"size": 0, "content_type": None}

    def chunks() -> Iterator[bytes]:
        while chunk := stream.read(CHUNK_SIZE):
            if seen["size"] == 0:
                fmt = sniff_format(chunk[:16])
                content_type = ALLOWED[kind].get(fmt) if fmt else None
                if content_type is None:
                    raise UnsupportedMedia(f"This file type is not allowed for {kind}")
                seen["content_type"] = content_type
            seen["size"] += len(chunk)
            if seen["size"] > max_bytes:
                raise MediaTooLarge(f"{kind} files can be at most {max_bytes // (1024 * 1024)} MB")
            if used + seen["size"] > quota:
                raise StorageQuotaReached("You have reached the storage limit for evidence files")
            digest.update(chunk)
            yield chunk
        if seen["size"] == 0:
            raise InvalidMedia("The file is empty")

    asset_id = uuid.uuid4()
    key = f"{complaint.id}/{asset_id}"
    storage.save(key, chunks())  # raises, and leaves nothing behind, on any validation error
    try:
        sha = digest.hexdigest()
        if kind == "video" and db.scalar(
            select(MediaAsset.id).where(MediaAsset.kind == "video", MediaAsset.sha256 == sha)
        ):
            raise DuplicateEvidence("This video has already been used as evidence")
        asset = MediaAsset(
            id=asset_id,
            complaint_id=complaint.id,
            user_id=user_id,
            kind=kind,
            content_type=seen["content_type"],
            size_bytes=seen["size"],
            sha256=sha,
            storage_key=key,
            client_captured_at=captured,
        )
        db.add(asset)
        db.flush()
        record_audit_event(
            db,
            action="media.uploaded",
            entity_type="media_asset",
            entity_id=asset.id,
            actor_user_id=user_id,
            metadata={
                "complaint_id": str(complaint.id),
                "kind": kind,
                "content_type": asset.content_type,
                "size_bytes": asset.size_bytes,
            },
        )
        db.commit()
    except IntegrityError as exc:  # lost a race on the unique video hash
        db.rollback()
        storage.delete(key)
        if kind == "video":
            raise DuplicateEvidence("This video has already been used as evidence") from exc
        raise
    except BaseException:
        db.rollback()
        storage.delete(key)
        raise
    return asset


def list_media(db: Session, *, user_id: uuid.UUID, complaint_id: uuid.UUID) -> list[MediaAsset]:
    _own_complaint(db, user_id=user_id, complaint_id=complaint_id, must_be_draft=False)
    return list(
        db.scalars(
            select(MediaAsset)
            .where(MediaAsset.complaint_id == complaint_id)
            .order_by(MediaAsset.created_at, MediaAsset.id)
        )
    )


def get_own_media(db: Session, *, user_id: uuid.UUID, media_id: uuid.UUID) -> MediaAsset:
    asset = db.scalar(
        select(MediaAsset).where(MediaAsset.id == media_id, MediaAsset.user_id == user_id)
    )
    if asset is None:
        raise MediaNotFound("Media not found")
    return asset


def delete_media(
    db: Session, storage: MediaStorage, *, user_id: uuid.UUID, media_id: uuid.UUID
) -> None:
    asset = get_own_media(db, user_id=user_id, media_id=media_id)
    if asset.kind == "video":
        raise VideoCannotBeDeleted("A recorded video is kept as proof and cannot be deleted")
    _own_complaint(db, user_id=user_id, complaint_id=asset.complaint_id, must_be_draft=True)
    key, kind = asset.storage_key, asset.kind
    db.delete(asset)
    record_audit_event(
        db,
        action="media.deleted",
        entity_type="media_asset",
        entity_id=asset.id,
        actor_user_id=user_id,
        metadata={"complaint_id": str(asset.complaint_id), "kind": kind},
    )
    db.commit()
    storage.delete(key)  # after commit: a leftover file is harmless, a missing one is not


def request_evidence_exception(
    db: Session, *, user_id: uuid.UUID, complaint_id: uuid.UUID, reason: str
) -> EvidenceException:
    """Ask for the assisted alternative when the citizen cannot record a fresh video."""
    complaint = _own_complaint(db, user_id=user_id, complaint_id=complaint_id, must_be_draft=True)
    reason = reason.strip()
    if len(reason) < 10:
        raise InvalidMedia("Please say briefly why you cannot record a video")
    if _count(db, complaint.id, "video") > 0:
        raise EvidenceConflict("This complaint already has a video")
    if db.scalar(
        select(EvidenceException.id).where(EvidenceException.complaint_id == complaint.id)
    ):
        raise EvidenceConflict("An assisted-alternative request already exists")
    exc = EvidenceException(
        complaint_id=complaint.id, user_id=user_id, reason=reason, status="pending_review"
    )
    db.add(exc)
    db.flush()
    record_audit_event(
        db,
        action="evidence_exception.requested",
        entity_type="evidence_exception",
        entity_id=exc.id,
        actor_user_id=user_id,
        metadata={"complaint_id": str(complaint.id)},  # the reason text stays out of the log
    )
    db.commit()
    return exc


def evidence_summary(db: Session, *, user_id: uuid.UUID, complaint_id: uuid.UUID) -> dict:
    """Counts, assisted-alternative status, and whether the evidence rule is met.

    The rule: at least one fresh video, or an approved assisted alternative.
    """
    _own_complaint(db, user_id=user_id, complaint_id=complaint_id, must_be_draft=False)
    counts = {k: _count(db, complaint_id, k) for k in ("video", "audio", "document")}
    exc = db.scalar(select(EvidenceException).where(EvidenceException.complaint_id == complaint_id))
    exc_status = exc.status if exc else None
    return {
        "video_count": counts["video"],
        "audio_count": counts["audio"],
        "document_count": counts["document"],
        "assisted_alternative_status": exc_status,
        "evidence_requirement_met": counts["video"] > 0 or exc_status == "approved",
    }


def pending_evidence_exceptions(db: Session) -> list[EvidenceException]:
    """Requests waiting for a person, oldest first. For operators only: no HTTP route uses this."""
    query = (
        select(EvidenceException)
        .where(EvidenceException.status == "pending_review")
        .order_by(EvidenceException.created_at)
    )
    return list(db.scalars(query))


def decide_evidence_exception(
    db: Session, *, exception_id: uuid.UUID, approve: bool, reviewer: str
) -> EvidenceException:
    """Record a person's decision on an assisted-alternative request. A decision is final."""
    reviewer = reviewer.strip()
    if not reviewer:
        raise InvalidMedia("The reviewer's name is required")
    # The row lock stops two reviewers deciding the same request (no effect on SQLite).
    exc = db.get(EvidenceException, exception_id, with_for_update=True)
    if exc is None:
        raise EvidenceConflict("No such request")
    if exc.status != "pending_review":
        raise EvidenceConflict(f"This request was already {exc.status}")
    exc.status = "approved" if approve else "rejected"
    record_audit_event(
        db,
        action=f"evidence_exception.{exc.status}",
        entity_type="evidence_exception",
        entity_id=exc.id,
        metadata={"complaint_id": str(exc.complaint_id), "reviewer": reviewer[:100]},
    )
    db.commit()
    return exc
