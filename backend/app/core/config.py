from functools import lru_cache

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.services.contacts import normalize_contact


class Settings(BaseSettings):
    """Application settings, read from environment variables or a local .env file."""

    # hide_input_in_errors: a bad setting must not print contacts or secrets into the log.
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", hide_input_in_errors=True)

    app_env: str = "development"
    cors_origins: str = "http://localhost:3000"
    database_url: str = "postgresql+psycopg://janawaz:janawaz@localhost:5432/janawaz"

    # Phase 3: evidence media. Local disk for now; swap the storage adapter for S3 later.
    media_root: str = "./var/media"
    max_video_bytes: int = 60 * 1024 * 1024
    max_audio_bytes: int = 25 * 1024 * 1024
    max_document_bytes: int = 15 * 1024 * 1024
    max_videos_per_complaint: int = 3
    max_audio_per_complaint: int = 5
    max_documents_per_complaint: int = 10

    # Authentication (login by one-time code). `auth_secret` signs OTP hashes; it MUST be set to a
    # long random value outside development (the app refuses to issue codes otherwise).
    auth_secret: str = "dev-only-insecure-secret"
    otp_sender: str = "console"  # "console" is allowed in development only
    otp_ttl_seconds: int = 600
    otp_max_attempts: int = 5
    otp_resend_cooldown_seconds: int = 60
    otp_max_requests_per_hour: int = 5
    session_ttl_days: int = 7

    # Phase 4: AI. Outputs are suggestions only. "fake" is allowed in development only.
    ai_provider: str = "fake"  # "fake" | "anthropic"
    ai_api_key: str = ""
    ai_model: str = "claude-sonnet-5-5"
    ai_timeout_seconds: float = 30.0
    ai_max_requests_per_hour: int = 20
    ai_max_input_chars: int = 5000

    # Phase 4 slice 2: voice to text. "fake" is allowed in development only.
    speech_provider: str = "fake"  # "fake" | "openai_whisper"
    speech_api_key: str = ""
    speech_base_url: str = "https://api.openai.com/v1"  # any Whisper-compatible server works
    speech_model: str = "whisper-1"
    speech_default_language: str = "hi"
    speech_timeout_seconds: float = 120.0
    speech_max_requests_per_hour: int = 10

    # Phase 6: submission by email. "console" is development only (nothing is really sent).
    email_sender: str = "console"  # "console" | "smtp"
    email_from: str = ""
    email_reply_to: str = ""  # where the authority's replies should go (JanAwaz inbox)
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_starttls: bool = True
    smtp_timeout_seconds: float = 30.0
    # JSON file of verified official recipients. Empty = the packaged (empty) default file.
    recipients_file: str = ""
    # JSON file of verified deadlines and escalation levels. Empty = the packaged empty file.
    rules_file: str = ""
    submission_max_per_hour: int = 5
    email_max_attachment_bytes: int = 15 * 1024 * 1024

    # Phase 7.4: hardening.
    # Only set TRUST_PROXY_HEADERS=true behind a reverse proxy you control that overwrites
    # X-Forwarded-For; otherwise a client could pick its own address and dodge per-address limits.
    trust_proxy_headers: bool = False
    auth_ip_max_requests_per_minute: int = 20  # per address, for /auth/otp/request and /verify
    max_drafts_per_user: int = 50  # unsubmitted drafts a person may hold at once
    max_media_bytes_per_user: int = 2 * 1024 * 1024 * 1024  # all evidence files of one person
    max_request_body_bytes: int = 210 * 1024 * 1024  # refuse larger bodies before reading them

    # Phase 7.5: supervised pilot switches. A change takes effect after a restart.
    sending_enabled: bool = True  # false = nothing new is sent to any authority
    # Comma-separated emails and mobile numbers allowed to log in. Empty = no invite list.
    pilot_invited_contacts: str = ""

    @field_validator("pilot_invited_contacts")
    @classmethod
    def _check_invited(cls, value: str) -> str:
        _parse_contacts(value)  # a typo must stop the server, not silently lock someone out
        return value

    @property
    def invited_contacts(self) -> frozenset[tuple[str, str]]:
        """(kind, normalized value) for each invited contact."""
        return _parse_contacts(self.pilot_invited_contacts)

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


def _parse_contacts(value: str) -> frozenset[tuple[str, str]]:
    found = set()
    for number, item in enumerate((p.strip() for p in value.split(",")), start=1):
        if not item:
            continue
        kind = "email" if "@" in item else "mobile"
        try:
            found.add((kind, normalize_contact(kind, item)))
        except ValueError:
            raise ValueError(f"PILOT_INVITED_CONTACTS entry {number} is not valid") from None
    return frozenset(found)


@lru_cache
def get_settings() -> Settings:
    return Settings()
