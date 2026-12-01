import uuid
from pathlib import Path

from fastapi import HTTPException

from app.core.config import get_settings
from app.services.storage import LocalDiskStorage, MediaStorage


def get_current_user_id() -> uuid.UUID:
    """The logged-in user. PLACEHOLDER until login/OTP exists.

    Until then every endpoint that uses it answers 401, because a user id taken from the
    request itself would let anyone act as anyone. The authentication work replaces this
    function; tests override it.
    """
    raise HTTPException(status_code=401, detail="Authentication is not available yet")


def get_storage() -> MediaStorage:
    return LocalDiskStorage(Path(get_settings().media_root))
