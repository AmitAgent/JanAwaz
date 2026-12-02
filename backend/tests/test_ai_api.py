import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.api import deps
from app.api.deps import get_ai_provider, get_current_user_id
from app.core.config import Settings
from app.db.session import get_db
from app.main import app
from app.models import AuditEvent, User
from app.services import complaints as svc
from app.services.ai import AiOutputInvalid, AiProviderError, DraftSuggestion, drafting
from app.services.ai.anthropic import AnthropicProvider
from app.services.ai.fake import FakeProvider
from app.services.complaints import create_draft_complaint

SECRET_TEXT = "Meter reading 4455 is wrong, my phone is 9876500000"


class Failing:
    name = "failing"

    def __init__(self, exc):
        self.exc = exc

    def draft_complaint(self, *, text, language):
        raise self.exc


@pytest.fixture
def ctx(db):
    alice, bob = User(), User()
    db.add_all([alice, bob])
    db.commit()
    complaint = create_draft_complaint(db, user_id=alice.id, title="orig", description="orig d")
    current = {"id": alice.id}
    provider = {"p": FakeProvider()}
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user_id] = lambda: current["id"]
    app.dependency_overrides[get_ai_provider] = lambda: provider["p"]
    yield TestClient(app), alice, bob, complaint, current, provider, db
    app.dependency_overrides.clear()


def _draft(client, cid, text="No power in our street since morning", **extra):
    return client.post(f"/complaints/{cid}/ai/draft", json={"text": text, **extra})


def test_requires_login():
    client = TestClient(app)
    cid = uuid.uuid4()
    assert client.post(f"/complaints/{cid}/ai/draft", json={"text": "x"}).status_code == 401
    assert client.patch(f"/complaints/{cid}", json={"title": "x"}).status_code == 401


def test_draft_returns_suggestion_and_saves_nothing(ctx):
    client, _, _, complaint, _, _, db = ctx
    r = _draft(client, complaint.id)
    assert r.status_code == 200
    body = r.json()
    assert body["ai_generated"] is True
    assert body["suggestion"]["category"] == "no_power"
    db.refresh(complaint)
    assert (complaint.title, complaint.description, complaint.category) == ("orig", "orig d", None)


def test_other_users_complaint_is_404_and_calls_no_ai(ctx):
    client, _, bob, complaint, current, provider, db = ctx
    current["id"] = bob.id
    provider["p"] = Failing(AssertionError("must not be called"))
    assert _draft(client, complaint.id).status_code == 404
    assert _draft(client, uuid.uuid4()).status_code == 404
    assert (
        db.scalars(select(AuditEvent).where(AuditEvent.action == "ai.draft_requested")).all() == []
    )


def test_input_limits(ctx):
    client, _, _, complaint, _, _, _ = ctx
    assert _draft(client, complaint.id, text="   ").status_code == 422
    assert client.post(f"/complaints/{complaint.id}/ai/draft", json={}).status_code == 422
    assert _draft(client, complaint.id, text="a" * 5001).status_code == 413


def test_audit_event_has_sizes_not_content(ctx):
    client, alice, _, complaint, _, _, db = ctx
    assert _draft(client, complaint.id, text=SECRET_TEXT).status_code == 200
    event = db.scalar(select(AuditEvent).where(AuditEvent.action == "ai.draft_requested"))
    assert event.actor_user_id == alice.id and event.entity_id == complaint.id
    assert event.event_metadata == {"provider": "fake", "input_chars": len(SECRET_TEXT)}
    assert "4455" not in str(event.event_metadata)


def test_rate_limit_counts_failures_too(ctx, monkeypatch):
    client, _, _, complaint, _, provider, _ = ctx
    monkeypatch.setattr(drafting, "get_settings", lambda: Settings(ai_max_requests_per_hour=2))
    provider["p"] = Failing(AiProviderError("down"))
    assert _draft(client, complaint.id).status_code == 502
    provider["p"] = FakeProvider()
    assert _draft(client, complaint.id).status_code == 200
    r = _draft(client, complaint.id)
    assert r.status_code == 429 and int(r.headers["Retry-After"]) > 0


@pytest.mark.parametrize(
    "exc", [AiProviderError("key sk-live-123 rejected"), AiOutputInvalid("junk")]
)
def test_provider_failures_are_502_without_details(ctx, exc):
    client, _, _, complaint, _, provider, _ = ctx
    provider["p"] = Failing(exc)
    r = _draft(client, complaint.id)
    assert r.status_code == 502
    assert "sk-live" not in r.text and "write the complaint yourself" in r.json()["detail"]


def test_citizen_accepts_a_suggestion_with_patch(ctx):
    client, _, _, complaint, _, _, db = ctx
    s = _draft(client, complaint.id).json()["suggestion"]
    s["title"] = s["title"] + " (edited by me)"
    r = client.patch(
        f"/complaints/{complaint.id}",
        json={"title": s["title"], "category": s["category"], "description": s["description"]},
    )
    assert r.status_code == 200 and r.json()["title"].endswith("(edited by me)")
    assert r.json()["category"] == "no_power" and r.json()["status"] == "draft"
    event = db.scalars(
        select(AuditEvent).where(AuditEvent.action == "complaint.draft_updated")
    ).one()
    assert event.event_metadata == {"fields": ["category", "title", "description"]}


def test_patch_changes_only_sent_fields_and_can_clear(ctx):
    client, _, _, complaint, _, _, _ = ctx
    r = client.patch(f"/complaints/{complaint.id}", json={"category": "billing"})
    assert r.json()["title"] == "orig" and r.json()["category"] == "billing"
    r = client.patch(f"/complaints/{complaint.id}", json={"title": None})
    assert r.json()["title"] is None and r.json()["category"] == "billing"


def test_patch_validation_and_ownership(ctx):
    client, _, bob, complaint, current, _, _ = ctx
    assert (
        client.patch(f"/complaints/{complaint.id}", json={"category": "bogus"}).status_code == 422
    )
    assert client.patch(f"/complaints/{complaint.id}", json={"title": "x" * 201}).status_code == 422
    assert (
        client.patch(f"/complaints/{complaint.id}", json={"status": "submitted"}).status_code == 200
    )
    # status is not editable: the extra field is ignored
    assert client.get(f"/complaints/{complaint.id}").json()["status"] == "draft"
    current["id"] = bob.id
    assert client.patch(f"/complaints/{complaint.id}", json={"title": "hijack"}).status_code == 404
    assert client.patch(f"/complaints/{uuid.uuid4()}", json={"title": "x"}).status_code == 404


def test_update_refuses_non_drafts(ctx):
    # The database only allows "draft" until submission exists (Phase 6), so the status is
    # changed in memory only: the guard must fire before anything is written.
    _, alice, _, complaint, _, _, db = ctx
    with db.no_autoflush:
        complaint.status = "submitted"
        with pytest.raises(svc.ComplaintNotEditable):
            svc.update_draft_complaint(
                db, user_id=alice.id, complaint_id=complaint.id, changes={"title": "late edit"}
            )
    db.rollback()


def test_provider_selection_fails_closed(monkeypatch):
    def pick(**kw):
        monkeypatch.setattr(deps, "get_settings", lambda: Settings(**kw))
        return deps.get_ai_provider()

    assert isinstance(pick(app_env="development", ai_provider="fake"), FakeProvider)
    assert isinstance(
        pick(ai_provider="anthropic", ai_api_key="k", app_env="production"), AnthropicProvider
    )
    for kw in (
        {"app_env": "production", "ai_provider": "fake"},
        {"ai_provider": "anthropic", "ai_api_key": ""},
        {"ai_provider": "something-else"},
    ):
        with pytest.raises(Exception) as exc:
            pick(**kw)
        assert exc.value.status_code == 503


def test_suggestion_type_is_a_plain_model():
    assert DraftSuggestion(title="t", category="billing", description="d").missing_details == []
