from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings, read from environment variables or a local .env file."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://janawaz:janawaz@localhost:5432/janawaz"

    # Phase 3: evidence media. Local disk for now; swap the storage adapter for S3 later.
    media_root: str = "./var/media"
    max_video_bytes: int = 200 * 1024 * 1024
    max_audio_bytes: int = 25 * 1024 * 1024
    max_document_bytes: int = 15 * 1024 * 1024
    max_videos_per_complaint: int = 3
    max_audio_per_complaint: int = 5
    max_documents_per_complaint: int = 10


@lru_cache
def get_settings() -> Settings:
    return Settings()
