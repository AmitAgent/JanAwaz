import pytest
from fastapi.testclient import TestClient

from app.api import deps
from app.api.deps import get_otp_sender, get_storage
from app.core.config import Settings
from app.db.session import get_db
from app.main import app
from app.services import auth as auth_svc
from app.services.storage import LocalDiskStorage

PDF = b"%PDF-1.7\n" + b"x" * 64


class Capture:
    def __init__(self):
        self.sent = []

    def send(self, *, kind, contact, code):
        self.sent.append((kind, contact, code))


@pytest.fixture
def ctx(db, tmp_path, monkeypatch):
    s = Settings(auth_secret="x" * 40, otp_resend_cooldown_seconds=0)
    monkeypatch.setattr(auth_svc, "get_settings", lambda: s)
    sender = Capture()
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_otp_sender] = lambda: sender
    app.dependency_overrides[get_storage] = lambda: LocalDiskStorage(tmp_path / "media")
    # NOTE: get_current_user_id is NOT overridden: these tests use real tokens.
    yield TestClient(app), sender
    app.dependency_overrides.clear()


def _login(client, sender, value="9876543210"):
    r = client.post("/auth/otp/request", json={"kind": "mobile", "value": value})
    assert r.status_code == 202
    r = client.post(
        "/auth/otp/verify", json={"kind": "mobile", "value": value, "code": sender.sent[-1][2]}
    )
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_full_login_me_logout_flow(ctx):
    client, sender = ctx
    assert client.get("/auth/me").status_code == 401
    headers = _login(client, sender)
    me = client.get("/auth/me", headers=headers).json()
    assert me["contacts"] == [{"kind": "mobile", "masked": "+91******3210"}]
    assert client.post("/auth/logout", headers=headers).status_code == 204
    assert client.get("/auth/me", headers=headers).status_code == 401


def test_request_response_is_uniform_and_validates_format(ctx):
    client, _ = ctx
    r = client.post("/auth/otp/request", json={"kind": "mobile", "value": "9876543210"})
    assert r.status_code == 202 and set(r.json()) == {"expires_in_seconds", "resend_after_seconds"}
    assert (
        client.post("/auth/otp/request", json={"kind": "mobile", "value": "12"}).status_code == 422
    )
    assert client.post("/auth/otp/request", json={"kind": "fax", "value": "1"}).status_code == 422


def test_bad_code_is_400(ctx):
    client, _ = ctx
    client.post("/auth/otp/request", json={"kind": "email", "value": "a@b.com"})
    r = client.post(
        "/auth/otp/verify", json={"kind": "email", "value": "a@b.com", "code": "abcdef"}
    )
    assert r.status_code == 400 and r.json()["detail"] == "Invalid or expired code"


def test_rate_limit_returns_429_with_retry_after(ctx, monkeypatch):
    client, _ = ctx
    s = Settings(auth_secret="x" * 40, otp_resend_cooldown_seconds=60)
    monkeypatch.setattr(auth_svc, "get_settings", lambda: s)
    assert (
        client.post("/auth/otp/request", json={"kind": "mobile", "value": "9876543210"}).status_code
        == 202
    )
    r = client.post("/auth/otp/request", json={"kind": "mobile", "value": "9876543210"})
    assert r.status_code == 429 and int(r.headers["Retry-After"]) > 0


@pytest.mark.parametrize(
    "header", [None, "", "Bearer", "Bearer ", "Basic abc", "Bearer not-a-real-token"]
)
def test_protected_endpoints_reject_missing_or_bad_tokens(ctx, header):
    client, _ = ctx
    headers = {"Authorization": header} if header is not None else {}
    for method, path in [
        ("get", "/connections"),
        ("get", "/complaints"),
        ("post", "/complaints"),
        ("get", "/auth/me"),
    ]:
        r = getattr(client, method)(path, headers=headers)
        assert r.status_code == 401, (method, path, header)
        assert r.headers["www-authenticate"] == "Bearer"


def test_console_sender_refused_outside_development(monkeypatch):
    monkeypatch.setattr(deps, "get_settings", lambda: Settings(app_env="production"))
    with pytest.raises(Exception) as exc:
        deps.get_otp_sender()
    assert getattr(exc.value, "status_code", None) == 503


def test_console_sender_allowed_in_development(monkeypatch):
    monkeypatch.setattr(deps, "get_settings", lambda: Settings(app_env="development"))
    assert deps.get_otp_sender() is not None


def test_connections_and_complaints_work_with_a_real_login(ctx):
    client, sender = ctx
    alice = _login(client, sender, "9876543210")
    bob = _login(client, sender, "9876543211")

    link = client.post(
        "/connections", json={"discom": "SBPDCL", "ca_number": "ab-123 45"}, headers=alice
    )
    assert link.status_code == 200 and link.json()["ca_number_normalized"]
    cid = link.json()["id"]
    again = client.post(
        "/connections", json={"discom": "SBPDCL", "ca_number": "AB12345"}, headers=alice
    )
    assert again.json()["id"] == cid  # idempotent, same connection
    assert [c["id"] for c in client.get("/connections", headers=alice).json()] == [cid]
    assert client.get("/connections", headers=bob).json() == []
    bad = client.post("/connections", json={"discom": "SBPDCL", "ca_number": "!"}, headers=alice)
    assert bad.status_code == 422

    c = client.post("/complaints", json={"connection_id": cid, "title": "No power"}, headers=alice)
    assert c.status_code == 201 and c.json()["status"] == "draft"
    complaint_id = c.json()["id"]

    # Bob links the same connection but still sees none of Alice's complaints.
    client.post("/connections", json={"discom": "SBPDCL", "ca_number": "AB12345"}, headers=bob)
    assert client.get(f"/connections/{cid}/complaints", headers=bob).json() == []
    assert [
        x["id"] for x in client.get(f"/connections/{cid}/complaints", headers=alice).json()
    ] == [complaint_id]
    assert client.get(f"/complaints/{complaint_id}", headers=bob).status_code == 404
    assert client.get("/complaints", headers=bob).json() == []
    # Bob cannot start a complaint on a connection he has not linked.
    carol = _login(client, sender, "9876543212")
    r = client.post("/complaints", json={"connection_id": cid}, headers=carol)
    assert r.status_code == 404
    assert client.get(f"/connections/{cid}/complaints", headers=carol).status_code == 404


def test_media_endpoints_now_work_with_a_real_login(ctx):
    client, sender = ctx
    alice = _login(client, sender, "9876543210")
    bob = _login(client, sender, "9876543211")
    cid = client.post("/complaints", json={}, headers=alice).json()["id"]

    up = client.post(
        f"/complaints/{cid}/media",
        data={"kind": "document"},
        files={"file": ("x.bin", PDF, "application/octet-stream")},
        headers=alice,
    )
    assert up.status_code == 201, up.text
    assert client.get(f"/complaints/{cid}/media", headers=alice).status_code == 200
    assert client.get(f"/complaints/{cid}/media", headers=bob).status_code == 404
    assert client.get(f"/media/{up.json()['id']}/content", headers=bob).status_code == 404
    assert client.get(f"/media/{up.json()['id']}/content", headers=alice).content == PDF
