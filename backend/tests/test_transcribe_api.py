import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.api import deps
from app.api.deps import get_current_user_id, get_speech_provider, get_storage
from app.core.config import Settings
from app.db.session import get_db
from app.main import app
from app.models import AuditEvent, User
from app.services.ai import AiProviderError
from app.services.ai import transcription as tsvc
from app.services.ai.speech import FakeSpeechProvider, OpenAIWhisperProvider, Transcript
from app.services.complaints import create_draft_complaint
from app.services.storage import LocalDiskStorage

OGG = b"OggS" + b"\x00" * 64
PDF = b"%PDF-1.7\n" + b"x" * 64


class Scripted:
    name = "scripted"

    def __init__(self, text="बिजली नहीं है", exc=None):
        self.text, self.exc, self.calls = text, exc, []

    def transcribe(self, *, audio, content_type, language):
        self.calls.append((audio, content_type, language))
        if self.exc:
            raise self.exc
        return Transcript(text=self.text, language=language)


@pytest.fixture
def ctx(db, tmp_path):
    alice, bob = User(), User()
    db.add_all([alice, bob])
    db.commit()
    complaint = create_draft_complaint(db, user_id=alice.id)
    current = {"id": alice.id}
    speech = {"p": FakeSpeechProvider()}
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_storage] = lambda: LocalDiskStorage(tmp_path / "media")
    app.dependency_overrides[get_current_user_id] = lambda: current["id"]
    app.dependency_overrides[get_speech_provider] = lambda: speech["p"]
    client = TestClient(app)
    audio = client.post(
        f"/complaints/{complaint.id}/media",
        data={"kind": "audio"},
        files={"file": ("a.bin", OGG, "application/octet-stream")},
    ).json()
    doc = client.post(
        f"/complaints/{complaint.id}/media",
        data={"kind": "document"},
        files={"file": ("a.bin", PDF, "application/octet-stream")},
    ).json()
    yield client, alice, bob, audio["id"], doc["id"], current, speech, db
    app.dependency_overrides.clear()


def test_requires_login():
    r = TestClient(app).post(f"/media/{uuid.uuid4()}/ai/transcribe")
    assert r.status_code == 401


def test_transcribes_own_audio_without_a_body(ctx):
    client, _, _, audio_id, _, _, speech, _ = ctx
    speech["p"] = Scripted("मेरे घर की बिजली नहीं है")
    r = client.post(f"/media/{audio_id}/ai/transcribe")
    assert r.status_code == 200
    assert r.json() == {
        "text": "मेरे घर की बिजली नहीं है",
        "language": "hi",  # the default
        "truncated": False,
        "ai_generated": True,
    }
    audio, content_type, language = speech["p"].calls[0]
    assert audio == OGG and content_type == "audio/ogg" and language == "hi"


def test_language_can_be_overridden(ctx):
    client, _, _, audio_id, _, _, speech, _ = ctx
    speech["p"] = Scripted()
    r = client.post(f"/media/{audio_id}/ai/transcribe", json={"language": "mai"})
    assert r.json()["language"] == "mai" and speech["p"].calls[0][2] == "mai"


def test_other_users_audio_is_404_and_calls_nothing(ctx):
    client, _, bob, audio_id, _, current, speech, db = ctx
    current["id"] = bob.id
    speech["p"] = Scripted()
    assert client.post(f"/media/{audio_id}/ai/transcribe").status_code == 404
    assert client.post(f"/media/{uuid.uuid4()}/ai/transcribe").status_code == 404
    assert speech["p"].calls == []
    assert (
        db.scalars(select(AuditEvent).where(AuditEvent.action == "ai.transcribe_requested")).all()
        == []
    )


def test_only_audio_can_be_transcribed(ctx):
    client, _, _, _, doc_id, _, speech, _ = ctx
    speech["p"] = Scripted()
    assert client.post(f"/media/{doc_id}/ai/transcribe").status_code == 422
    assert speech["p"].calls == []


def test_audit_has_provider_and_size_only(ctx):
    client, alice, _, audio_id, _, _, speech, db = ctx
    speech["p"] = Scripted("secret words spoken by the citizen")
    client.post(f"/media/{audio_id}/ai/transcribe")
    event = db.scalar(select(AuditEvent).where(AuditEvent.action == "ai.transcribe_requested"))
    assert event.actor_user_id == alice.id and str(event.entity_id) == audio_id
    assert event.event_metadata == {"provider": "scripted", "size_bytes": len(OGG)}


def test_rate_limit_counts_failures(ctx, monkeypatch):
    client, _, _, audio_id, _, _, speech, _ = ctx
    monkeypatch.setattr(tsvc, "get_settings", lambda: Settings(speech_max_requests_per_hour=2))
    speech["p"] = Scripted(exc=AiProviderError("down"))
    assert client.post(f"/media/{audio_id}/ai/transcribe").status_code == 502
    speech["p"] = Scripted()
    assert client.post(f"/media/{audio_id}/ai/transcribe").status_code == 200
    r = client.post(f"/media/{audio_id}/ai/transcribe")
    assert r.status_code == 429 and int(r.headers["Retry-After"]) > 0


def test_provider_failure_is_502_without_details(ctx):
    client, _, _, audio_id, _, _, speech, _ = ctx
    speech["p"] = Scripted(exc=AiProviderError("key sk-live-1 rejected"))
    r = client.post(f"/media/{audio_id}/ai/transcribe")
    assert r.status_code == 502 and "sk-live" not in r.text
    assert "type the complaint" in r.json()["detail"]


def test_silent_recording_is_422(ctx):
    client, _, _, audio_id, _, _, speech, _ = ctx
    speech["p"] = Scripted(text="")
    r = client.post(f"/media/{audio_id}/ai/transcribe")
    assert r.status_code == 422 and "No speech" in r.json()["detail"]


def test_long_transcripts_are_cut_to_the_drafting_limit(ctx, monkeypatch):
    client, _, _, audio_id, _, _, speech, _ = ctx
    monkeypatch.setattr(tsvc, "get_settings", lambda: Settings(ai_max_input_chars=10))
    speech["p"] = Scripted(text="a" * 50)
    body = client.post(f"/media/{audio_id}/ai/transcribe").json()
    assert body["text"] == "a" * 10 and body["truncated"] is True


def test_transcript_feeds_the_drafting_endpoint(ctx):
    # The intended flow: audio -> transcript (suggestion) -> draft (suggestion) -> PATCH.
    client, _, _, audio_id, _, _, speech, db = ctx
    speech["p"] = Scripted("मीटर के पास चिंगारी निकल रही है")
    app.dependency_overrides[deps.get_ai_provider] = lambda: deps.FakeProvider()
    text = client.post(f"/media/{audio_id}/ai/transcribe").json()["text"]
    complaint_id = client.get("/complaints").json()[0]["id"]
    r = client.post(f"/complaints/{complaint_id}/ai/draft", json={"text": text, "language": "hi"})
    assert r.status_code == 200 and r.json()["suggestion"]["category"] == "safety_hazard"


def test_provider_selection_fails_closed(monkeypatch):
    def pick(**kw):
        monkeypatch.setattr(deps, "get_settings", lambda: Settings(**kw))
        return deps.get_speech_provider()

    assert isinstance(pick(app_env="development", speech_provider="fake"), FakeSpeechProvider)
    assert isinstance(
        pick(speech_provider="openai_whisper", speech_api_key="k", app_env="production"),
        OpenAIWhisperProvider,
    )
    for kw in (
        {"app_env": "production", "speech_provider": "fake"},
        {"speech_provider": "openai_whisper", "speech_api_key": ""},
        {"speech_provider": "other"},
    ):
        with pytest.raises(Exception) as exc:
            pick(**kw)
        assert exc.value.status_code == 503
