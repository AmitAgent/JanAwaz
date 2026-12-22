import uuid
from pathlib import Path
from typing import Annotated

from fastapi import Depends, Header, HTTPException
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import get_db
from app.services.ai.anthropic import AnthropicProvider
from app.services.ai.base import AiProvider
from app.services.ai.fake import FakeProvider
from app.services.ai.speech import (
    FakeSpeechProvider,
    OpenAIWhisperProvider,
    SpeechProvider,
)
from app.services.auth import authenticate, is_invited
from app.services.email_sender import ConsoleEmailSender, EmailSender, SmtpEmailSender
from app.services.otp_sender import ConsoleOtpSender, EmailOtpSender, OtpSender
from app.services.storage import LocalDiskStorage, MediaStorage


def get_bearer_token(authorization: Annotated[str | None, Header()] = None) -> str:
    """The raw session token from `Authorization: Bearer <token>`, or 401."""
    scheme, _, token = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise HTTPException(
            status_code=401,
            detail="Not authenticated",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return token.strip()


def get_current_user_id(
    token: Annotated[str, Depends(get_bearer_token)],
    db: Annotated[Session, Depends(get_db)],
) -> uuid.UUID:
    """The logged-in user. Nothing else in the API may take a user id from the request."""
    user_id = authenticate(db, token)
    if user_id is None or not is_invited(db, user_id):
        raise HTTPException(
            status_code=401,
            detail="Not authenticated",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user_id


def get_otp_sender() -> OtpSender:
    """The login-code sender. The console sender exists for development only."""
    settings = get_settings()
    if settings.otp_sender == "console" and settings.app_env == "development":
        return ConsoleOtpSender()
    if settings.otp_sender == "email" and settings.smtp_host and settings.email_from:
        sender = SmtpEmailSender(
            host=settings.smtp_host,
            port=settings.smtp_port,
            from_address=settings.email_from,
            username=settings.smtp_username,
            password=settings.smtp_password,
            starttls=settings.smtp_starttls,
            timeout=settings.smtp_timeout_seconds,
        )
        return EmailOtpSender(sender, ttl_seconds=settings.otp_ttl_seconds)
    # Anything else: fail closed rather than pretend to send.
    raise HTTPException(status_code=503, detail="Login is not available right now")


def require_sending_enabled() -> None:
    """The pilot kill switch for anything that goes to an authority."""
    if not get_settings().sending_enabled:
        raise HTTPException(status_code=503, detail="Sending is paused right now")


def get_storage() -> MediaStorage:
    return LocalDiskStorage(Path(get_settings().media_root))


def get_ai_provider() -> AiProvider:
    """The AI provider. The fake one exists for development only; fail closed otherwise."""
    settings = get_settings()
    if settings.ai_provider == "fake" and settings.app_env == "development":
        return FakeProvider()
    if settings.ai_provider == "anthropic" and settings.ai_api_key:
        return AnthropicProvider(
            api_key=settings.ai_api_key,
            model=settings.ai_model,
            timeout=settings.ai_timeout_seconds,
        )
    raise HTTPException(status_code=503, detail="AI assistance is not available right now")


def get_speech_provider() -> SpeechProvider:
    """The speech-to-text provider. The fake one is for development only; fail closed otherwise."""
    settings = get_settings()
    if settings.speech_provider == "fake" and settings.app_env == "development":
        return FakeSpeechProvider()
    if settings.speech_provider == "openai_whisper" and settings.speech_api_key:
        return OpenAIWhisperProvider(
            api_key=settings.speech_api_key,
            base_url=settings.speech_base_url,
            model=settings.speech_model,
            timeout=settings.speech_timeout_seconds,
        )
    raise HTTPException(status_code=503, detail="Voice transcription is not available right now")


def get_email_sender() -> EmailSender:
    """The complaint email sender. Console is development only; fail closed otherwise."""
    settings = get_settings()
    if settings.email_sender == "console" and settings.app_env == "development":
        return ConsoleEmailSender()
    if settings.email_sender == "smtp" and settings.smtp_host and settings.email_from:
        return SmtpEmailSender(
            host=settings.smtp_host,
            port=settings.smtp_port,
            from_address=settings.email_from,
            username=settings.smtp_username,
            password=settings.smtp_password,
            starttls=settings.smtp_starttls,
            timeout=settings.smtp_timeout_seconds,
        )
    raise HTTPException(status_code=503, detail="Sending complaints is not available right now")
