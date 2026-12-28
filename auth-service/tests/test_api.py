"""Тести йдуть проти справжнього PostgreSQL (див. README)."""

import json
import os
import tempfile
from datetime import UTC, date, datetime, timedelta

os.environ.setdefault("JWT_KEY_FILE", os.path.join(tempfile.mkdtemp(), "key.pem"))
os.environ["COOKIE_SECURE"] = "false"
# Беремо лише окрему змінну, щоб тести ніколи не очистили робочу базу.
os.environ["DATABASE_URL"] = os.environ["TEST_DATABASE_URL"]

import jwt
import pytest
from fastapi.testclient import TestClient
from pika.exceptions import AMQPConnectionError
from prometheus_client import REGISTRY
from sqlalchemy import select, update

from app import config, events
from app.db import engine, make_db
from app.main import app
from app.models import Base, LoginSession, OutboxEvent, User

ANNA = {"email": "anna@example.com", "password": "correct horse", "full_name": "Анна"}


@pytest.fixture(autouse=True)
def clean_db():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)


@pytest.fixture
def client():
    return TestClient(app)


def bearer(response) -> dict:
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def register(client, **changes):
    return client.post("/api/auth/register", json=ANNA | changes)


def login(client, password=ANNA["password"], email=ANNA["email"]):
    return client.post("/api/auth/login", json={"email": email, "password": password})


def refresh_with(cookie):
    return TestClient(app, cookies={"refresh_token": cookie}).post("/api/auth/refresh")


def test_register_logs_in_and_never_exposes_password(client):
    r = register(client, email="Anna@Example.com")
    assert r.status_code == 201
    cookie = r.headers["set-cookie"]
    assert "HttpOnly" in cookie and "samesite=strict" in cookie.lower()
    profile = client.get("/api/users/me", headers=bearer(r)).json()
    assert profile["email"] == "anna@example.com"
    assert not any("password" in key for key in profile)
    with make_db() as db:
        assert db.scalar(select(User)).password_hash.startswith("$argon2id$")


def test_register_rejects_duplicate_and_bad_input(client):
    register(client)
    assert register(client, email="ANNA@example.com").status_code == 409
    for bad in ({"password": "short"}, {"email": "nope"}, {"full_name": "   "}):
        assert register(client, **({"email": "new@example.com"} | bad)).status_code == 422


def test_login(client):
    register(client)
    assert login(client).status_code == 200
    wrong, unknown = login(client, "wrong password"), login(client, email="x@example.com")
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()


def test_logout_kills_both_tokens(client):
    r = register(client)
    cookie = client.cookies["refresh_token"]
    assert client.post("/api/auth/logout").status_code == 204
    assert "refresh_token" not in client.cookies
    assert client.get("/api/users/me", headers=bearer(r)).status_code == 401
    assert refresh_with(cookie).status_code == 401


def test_refresh_rotates_and_allows_immediate_retry(client):
    register(client)
    first = client.cookies["refresh_token"]
    r = client.post("/api/auth/refresh")
    assert r.status_code == 200
    assert client.cookies["refresh_token"] != first
    assert client.get("/api/users/me", headers=bearer(r)).status_code == 200
    assert refresh_with(first).status_code == 200


def test_reusing_old_refresh_token_closes_session(client):
    register(client)
    stolen = client.cookies["refresh_token"]
    client.post("/api/auth/refresh")
    with make_db() as db:
        db.execute(update(LoginSession).values(rotated_at=datetime.now(UTC) - timedelta(minutes=1)))
        db.commit()
    assert refresh_with(stolen).status_code == 401
    assert client.post("/api/auth/refresh").status_code == 401


def test_expired_session_is_rejected(client):
    r = register(client)
    with make_db() as db:
        db.execute(update(LoginSession).values(expires_at=datetime.now(UTC)))
        db.commit()
    assert client.get("/api/users/me", headers=bearer(r)).status_code == 401
    assert client.post("/api/auth/refresh").status_code == 401


@pytest.mark.parametrize("cookie", ["", "garbage", "00000000-0000-0000-0000-000000000000.x"])
def test_malformed_refresh_cookie(cookie):
    assert refresh_with(cookie).status_code == 401


def test_profile_update(client):
    auth = bearer(register(client))
    body = {"full_name": " Анна Коваль ", "birth_date": "1998-04-12", "sex": "female", "height_cm": 171}
    r = client.patch("/api/users/me", headers=auth, json=body)
    assert r.status_code == 200
    assert r.json()["full_name"] == "Анна Коваль"
    r = client.patch("/api/users/me", headers=auth, json={"height_cm": None})
    assert r.json()["height_cm"] is None
    assert r.json()["birth_date"] == "1998-04-12"


@pytest.mark.parametrize(
    "bad",
    [
        {"full_name": None},
        {"full_name": ""},
        {"height_cm": 20},
        {"sex": "x"},
        {"birth_date": str(date.today() + timedelta(days=2))},
        {"email": "other@example.com"},
    ],
)
def test_profile_rejects_bad_values(client, bad):
    auth = bearer(register(client))
    assert client.patch("/api/users/me", headers=auth, json=bad).status_code == 422


def test_profile_requires_valid_token(client):
    r = register(client)
    assert client.get("/api/users/me").status_code == 401
    claims = jwt.decode(r.json()["access_token"], options={"verify_signature": False})
    forged = jwt.encode(claims, "x" * 32, algorithm="HS256")
    assert client.get("/api/users/me", headers={"Authorization": f"Bearer {forged}"}).status_code == 401


def test_change_password_signs_out_other_devices(client):
    here = bearer(register(client))
    other = TestClient(app)
    there = bearer(login(other))
    body = {"current_password": "wrong", "new_password": "brand new pass"}
    assert client.put("/api/users/me/password", headers=here, json=body).status_code == 403
    body["current_password"] = ANNA["password"]
    assert client.put("/api/users/me/password", headers=here, json=body).status_code == 204
    assert client.get("/api/users/me", headers=here).status_code == 200
    assert client.get("/api/users/me", headers=there).status_code == 401
    assert login(TestClient(app)).status_code == 401
    assert login(TestClient(app), "brand new pass").status_code == 200


def test_delete_account(client):
    auth = bearer(register(client))
    call = lambda pw: client.request("DELETE", "/api/users/me", headers=auth, json={"password": pw})
    assert call("wrong").status_code == 403
    assert call(ANNA["password"]).status_code == 204
    assert login(client).status_code == 401
    with make_db() as db:
        assert db.scalar(select(LoginSession)) is None


class FakeChannel:
    def __init__(self, broken=False):
        self.broken, self.sent = broken, []

    def basic_publish(self, exchange, routing_key, body, properties, mandatory):
        if self.broken:
            raise AMQPConnectionError
        self.sent.append((exchange, routing_key, json.loads(body)))


def test_deleted_account_event_waits_for_broker(client):
    auth = bearer(register(client))
    user_id = client.get("/api/users/me", headers=auth).json()["id"]
    client.request("DELETE", "/api/users/me", headers=auth, json={"password": ANNA["password"]})

    with pytest.raises(AMQPConnectionError):
        events.send_pending(FakeChannel(broken=True))
    channel = FakeChannel()
    events.send_pending(channel)
    events.send_pending(channel)  # вдруге надсилати вже нічого
    assert channel.sent == [("fitness.events", "user.deleted", {"user_id": user_id})]
    with make_db() as db:
        assert db.scalar(select(OutboxEvent)) is None


def test_other_service_can_verify_token_from_jwks(client):
    token = register(client).json()["access_token"]
    keys = jwt.PyJWKSet.from_dict(client.get("/api/auth/jwks.json").json())
    key = keys[jwt.get_unverified_header(token)["kid"]]
    claims = jwt.decode(
        token, key, algorithms=["ES256"], audience=config.JWT_AUDIENCE, issuer=config.JWT_ISSUER
    )
    assert claims["sub"]


def test_metrics(client):
    def value(name, **labels):
        return REGISTRY.get_sample_value(name, labels) or 0

    failed = {"method": "POST", "path": "/api/auth/login", "status": "401"}
    unmatched = {"method": "GET", "path": "unmatched", "status": "404"}
    before = [
        value("auth_events_total", event="login_failed"),
        value("http_requests_total", **failed),
        value("http_requests_total", **unmatched),
    ]
    login(client)
    client.get("/api/auth/random-1")
    client.get("/api/auth/random-2")
    after = [
        value("auth_events_total", event="login_failed"),
        value("http_requests_total", **failed),
        value("http_requests_total", **unmatched),
    ]
    assert [b - a for a, b in zip(before, after)] == [1, 1, 2]
    assert "http_request_duration_seconds_bucket" in client.get("/metrics").text
