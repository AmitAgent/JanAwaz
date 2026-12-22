"""Phase 7.5: invite list, send kill switch, readiness check and the status command."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy.exc import OperationalError

from app.api import deps
from app.api.deps import get_current_user_id, get_email_sender, get_otp_sender, get_storage
from app.core.config import Settings
from app.db.session import get_db
from app.jobs import pilot_status
from app.main import app
from app.services import auth as auth_svc


class Outbox:
    def __init__(self):
        self.codes = []

    def send(self, *, kind, contact, code):
        self.codes.append(code)


@pytest.fixture
def client(db):
    outbox = Outbox()
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_otp_sender] = lambda: outbox
    with TestClient(app) as c:
        c.outbox = outbox
        yield c
    app.dependency_overrides.clear()


def use(monkeypatch, **values):
    s = Settings(**values)
    monkeypatch.setattr(auth_svc, "get_settings", lambda: s)
    monkeypatch.setattr(deps, "get_settings", lambda: s)


def login(client, value="9800000000"):
    body = {"kind": "mobile", "value": value}
    assert client.post("/auth/otp/request", json=body).status_code == 202
    r = client.post("/auth/otp/verify", json={**body, "code": client.outbox.codes[-1]})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_invited_contacts_are_normalized():
    s = Settings(pilot_invited_contacts=" A@Example.com, 09800000000 ,")
    assert s.invited_contacts == {("email", "a@example.com"), ("mobile", "+919800000000")}


def test_a_typo_in_the_invite_list_stops_startup_without_printing_it():
    with pytest.raises(ValidationError) as error:
        Settings(pilot_invited_contacts="a@example.com,12345")
    assert "entry 2" in str(error.value)
    assert "a@example.com" not in str(error.value)


def test_only_invited_people_get_a_code(client, monkeypatch):
    use(monkeypatch, pilot_invited_contacts="+919800000000")
    r = client.post("/auth/otp/request", json={"kind": "mobile", "value": "9811111111"})
    assert r.status_code == 403
    assert client.outbox.codes == []
    assert client.get("/auth/me", headers=login(client)).status_code == 200


def test_removing_someone_from_the_list_ends_their_session(client, monkeypatch):
    use(monkeypatch, pilot_invited_contacts="+919800000000")
    headers = login(client)
    use(monkeypatch, pilot_invited_contacts="+919822222222")
    assert client.get("/auth/me", headers=headers).status_code == 401


@pytest.mark.parametrize("path", ["/complaints/{}/submissions", "/escalations/{}/submissions"])
def test_paused_sending_refuses_every_send_route(client, monkeypatch, path):
    use(monkeypatch, sending_enabled=False)
    app.dependency_overrides[get_current_user_id] = uuid.uuid4
    app.dependency_overrides[get_email_sender] = lambda: None
    app.dependency_overrides[get_storage] = lambda: None
    r = client.post(
        path.format(uuid.uuid4()),
        json={"send_hash": "0" * 64, "confirm": True},
        headers={"Idempotency-Key": "key-00000001"},
    )
    assert r.status_code == 503
    assert r.json()["detail"] == "Sending is paused right now"


def test_ready_needs_the_database(client):
    assert client.get("/health/ready").status_code == 200

    class Broken:
        def execute(self, *_):
            raise OperationalError("SELECT 1", {}, Exception("password=hunter2"))

    app.dependency_overrides[get_db] = Broken
    r = client.get("/health/ready")
    assert r.status_code == 503
    assert "hunter2" not in r.text


def test_status_is_clear_on_an_empty_database(db):
    assert not any(pilot_status.attention_counts(db).values())


def test_status_counts_a_waiting_video_request(db):
    from app.models import Complaint, EvidenceException, User

    user = User()
    db.add(user)
    db.flush()
    complaint = Complaint(user_id=user.id)
    db.add(complaint)
    db.flush()
    db.add(EvidenceException(complaint_id=complaint.id, user_id=user.id, reason="dark home"))
    db.commit()
    later = datetime.now(UTC) + timedelta(hours=1)
    assert pilot_status.attention_counts(db, later)["video exception requests waiting"] == 1
