"""Speech to text. A transcript is a suggestion: the citizen reads and corrects it before use."""

import re
from typing import Protocol

import httpx
from pydantic import BaseModel

from app.services.ai.base import AiOutputInvalid, AiProviderError

_EXTENSIONS = {
    "audio/webm": "webm",
    "audio/ogg": "ogg",
    "audio/mpeg": "mp3",
    "audio/wav": "wav",
    "audio/mp4": "m4a",
}


class Transcript(BaseModel):
    text: str
    language: str | None = None


class SpeechProvider(Protocol):
    name: str

    def transcribe(
        self, *, audio: bytes, content_type: str, language: str | None
    ) -> Transcript: ...


class FakeSpeechProvider:
    """Deterministic stand-in. Development and tests only."""

    name = "fake"

    def transcribe(self, *, audio: bytes, content_type: str, language: str | None) -> Transcript:
        return Transcript(
            text=f"[fake transcript of {len(audio)} bytes of {content_type}]",
            language=language,
        )


class OpenAIWhisperProvider:
    """Whisper-compatible `/audio/transcriptions` endpoint (OpenAI or a self-hosted server).

    Hindi works well. Maithili, Bhojpuri and Magahi are not reliably supported by Whisper:
    check quality on real recordings (see docs/phases/phase-4-ai.md) or add another provider.
    """

    name = "openai_whisper"

    def __init__(
        self,
        *,
        api_key: str,
        base_url: str,
        model: str,
        timeout: float = 120.0,
        client: httpx.Client | None = None,
    ) -> None:
        self._api_key = api_key
        self._url = base_url.rstrip("/") + "/audio/transcriptions"
        self._model = model
        self._client = client or httpx.Client(timeout=timeout)

    def transcribe(self, *, audio: bytes, content_type: str, language: str | None) -> Transcript:
        ext = _EXTENSIONS.get(content_type, "bin")
        data = {"model": self._model, "response_format": "json"}
        if language:
            data["language"] = language
        try:
            response = self._client.post(
                self._url,
                headers={"Authorization": f"Bearer {self._api_key}"},
                data=data,
                files={"file": (f"audio.{ext}", audio, content_type)},
            )
        except httpx.HTTPError as exc:
            raise AiProviderError("Speech service could not be reached") from exc
        if response.status_code != 200:
            raise AiProviderError(f"Speech service answered {response.status_code}")
        try:
            text = response.json()["text"]
        except (ValueError, KeyError, TypeError) as exc:
            raise AiOutputInvalid("Unreadable speech response") from exc
        if not isinstance(text, str):
            raise AiOutputInvalid("Unreadable speech response")
        return Transcript(text=re.sub(r"\s+", " ", text).strip(), language=language)
