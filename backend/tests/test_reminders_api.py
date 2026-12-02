import uuid
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.api.deps import get_current_user_id
from app.db.session import get_db
from app.main import app
from app.models import User
from app.services import reminders as svc
from app.services.email_sender import ConsoleEmailSender
from tests import test_reminders as base

_after, _submitted = base._after, base._submitted
env = base.env  # shared fixtures: pytest finds them by name in this module
storage = base.storage


@pytest.fixture
def ctx(db, storage, env):
    user, complaint, sub = _submitted(db, storage)
    svc.send_due_reminders(db, ConsoleEmailSender(), now=_after(sub, 20))
    current = {"id": user.id}
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user_id] = lambda: current["id"]
    yield SimpleNamespace(
        client=TestClient(app), user=user, complaint=complaint, sub=sub, current=current, db=db
    )
    app.dependency_overrides.clear()


def test_endpoints_need_login():
    client = TestClient(app)
    nil = uuid.UUID(int=0)
    assert client.get("/reminders").status_code == 401
    assert client.get(f"/complaints/{nil}/reminders").status_code == 401


def test_my_reminders(ctx):
    r = ctx.client.get("/reminders")
    assert r.status_code == 200
    (item,) = r.json()
    assert item["complaint_id"] == str(ctx.complaint.id)
    assert item["reference"] == ctx.sub.reference
    assert item["level"] == 1 and item["response_days"] == 15
    assert item["authority_name"] == "SBPDCL Grievance Cell"
    assert item["rule_source_url"] == "https://example.org/rules"
    assert item["rule_verified_on"] == "2026-12-02"
    assert item["email_status"] == "sent"


def test_reminders_for_one_complaint(ctx):
    r = ctx.client.get(f"/complaints/{ctx.complaint.id}/reminders")
    assert r.status_code == 200 and len(r.json()) == 1


def test_another_users_complaint_is_not_found(ctx):
    other = User()
    ctx.db.add(other)
    ctx.db.commit()
    ctx.current["id"] = other.id
    assert ctx.client.get("/reminders").json() == []
    assert ctx.client.get(f"/complaints/{ctx.complaint.id}/reminders").status_code == 404


def test_an_unknown_complaint_is_not_found(ctx):
    assert ctx.client.get(f"/complaints/{uuid.UUID(int=1)}/reminders").status_code == 404


def test_the_response_has_no_complaint_text_or_citizen_address(ctx):
    body = ctx.client.get("/reminders").text
    assert "sparks every evening" not in body and "citizen@example.org" not in body
