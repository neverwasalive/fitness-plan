"""Тести йдуть проти справжнього PostgreSQL (див. README)."""

import json
import os
import uuid
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace

# Беремо лише окрему змінну, щоб тести ніколи не очистили робочу базу.
os.environ["DATABASE_URL"] = os.environ["TEST_DATABASE_URL"]

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient
from jwt.algorithms import ECAlgorithm
from sqlalchemy import select

from app import auth, config, events
from app.db import engine, make_db
from app.main import app
from app.models import Base, Goal

ANNA, BOHDAN = uuid.uuid4(), uuid.uuid4()
KEY = ec.generate_private_key(ec.SECP256R1())
JWKS = {
    "keys": [
        json.loads(ECAlgorithm.to_jwk(KEY.public_key()))
        | {"kid": "test", "use": "sig", "alg": "ES256"}
    ]
}


def in_days(days: int) -> str:
    return str(date.today() + timedelta(days=days))


SLIM = {
    "title": "Мінус 6 кг до літа",
    "type": "lose_weight",
    "workouts_per_week": 4,
    "deadline": in_days(84),
    "start_weight_kg": 82,
    "target_weight_kg": 76,
}
HEALTH = {
    "title": "Рухатися щотижня",
    "type": "maintain_health",
    "workouts_per_week": 3,
    "deadline": in_days(365),
}


@pytest.fixture(autouse=True)
def clean_db():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)


@pytest.fixture(autouse=True)
def auth_service(monkeypatch):
    """Замість запиту до auth-service віддаємо тестовий публічний ключ."""
    client = jwt.PyJWKClient(config.JWKS_URL)
    monkeypatch.setattr(client, "fetch_data", lambda: JWKS)
    monkeypatch.setattr(auth, "_keys", client)
    return client


def token(user_id=ANNA, key=KEY, algorithm="ES256", **changes) -> str:
    claims = {
        "iss": config.JWT_ISSUER,
        "aud": config.JWT_AUDIENCE,
        "sub": str(user_id),
        "exp": datetime.now(UTC) + timedelta(minutes=10),
    }
    return jwt.encode(claims | changes, key, algorithm=algorithm, headers={"kid": "test"})


def as_user(user_id) -> TestClient:
    return TestClient(app, headers={"Authorization": f"Bearer {token(user_id)}"})


@pytest.fixture
def anna():
    return as_user(ANNA)


def test_create_goal(anna):
    r = anna.post("/api/goals", json=SLIM)
    assert r.status_code == 201
    goal = r.json()
    assert goal["horizon"] == "short"
    assert goal["status"] == "active"
    assert goal["start_date"] == str(date.today())
    assert goal["weekly_change_kg"] == -0.5
    assert anna.get(f"/api/goals/{goal['id']}").json() == goal


def test_health_goal_has_no_weight(anna):
    goal = anna.post("/api/goals", json=HEALTH).json()
    assert goal["horizon"] == "long"
    assert goal["weekly_change_kg"] is None


@pytest.mark.parametrize("days, horizon", [(1, "short"), (90, "short"), (91, "long")])
def test_horizon_depends_on_deadline(anna, days, horizon):
    goal = anna.post("/api/goals", json=HEALTH | {"deadline": in_days(days)}).json()
    assert goal["horizon"] == horizon


@pytest.mark.parametrize(
    "bad",
    [
        {"title": "   "},
        {"type": "fly"},
        {"workouts_per_week": 0},
        {"workouts_per_week": 8},
        {"deadline": in_days(0)},
        {"deadline": in_days(5 * 365 + 1)},
        {"target_weight_kg": 82},
        {"target_weight_kg": None},
        {"start_weight_kg": 5000},
        {"start_weight_kg": 82.55},
        {"type": "gain_muscle"},
        {"type": "maintain_health"},
        {"user_id": str(BOHDAN)},
    ],
)
def test_rejects_bad_goal(anna, bad):
    assert anna.post("/api/goals", json=SLIM | bad).status_code == 422
    assert anna.get("/api/goals").json() == []


def test_list_is_sorted_and_filtered(anna):
    long = anna.post("/api/goals", json=HEALTH).json()
    short = anna.post("/api/goals", json=SLIM).json()
    anna.put(f"/api/goals/{long['id']}/status", json={"status": "achieved"})

    def ids(query=""):
        return [goal["id"] for goal in anna.get(f"/api/goals{query}").json()]

    assert ids() == [short["id"], long["id"]]
    assert ids("?horizon=long") == [long["id"]]
    assert ids("?status=active") == [short["id"]]
    assert anna.get("/api/goals?horizon=forever").status_code == 422


def test_update_recalculates_horizon(anna):
    goal = anna.post("/api/goals", json=SLIM).json()
    r = anna.put(f"/api/goals/{goal['id']}", json=SLIM | {"deadline": in_days(168)})
    assert r.status_code == 200
    assert r.json()["horizon"] == "long"
    assert r.json()["weekly_change_kg"] == -0.25


def test_changing_type_clears_weight(anna):
    goal = anna.post("/api/goals", json=SLIM).json()
    updated = anna.put(f"/api/goals/{goal['id']}", json=HEALTH).json()
    assert updated["start_weight_kg"] is None and updated["target_weight_kg"] is None


def test_achieved_and_back(anna):
    goal = anna.post("/api/goals", json=SLIM).json()
    for status in ("achieved", "active"):
        r = anna.put(f"/api/goals/{goal['id']}/status", json={"status": status})
        assert r.json()["status"] == status
    assert anna.put(f"/api/goals/{goal['id']}/status", json={"status": "x"}).status_code == 422


def test_delete_goal(anna):
    url = f"/api/goals/{anna.post('/api/goals', json=SLIM).json()['id']}"
    assert anna.delete(url).status_code == 204
    assert anna.get(url).status_code == 404


def test_other_user_cannot_touch_goal(anna):
    goal = anna.post("/api/goals", json=SLIM).json()
    url = f"/api/goals/{goal['id']}"
    bohdan = as_user(BOHDAN)
    assert bohdan.get("/api/goals").json() == []
    assert bohdan.get(url).status_code == 404
    assert bohdan.put(url, json=HEALTH).status_code == 404
    assert bohdan.put(f"{url}/status", json={"status": "achieved"}).status_code == 404
    assert bohdan.delete(url).status_code == 404
    assert anna.get(url).json() == goal


def test_token_is_checked():
    def status(value):
        return TestClient(app).get("/api/goals", headers={"Authorization": value}).status_code

    stranger = ec.generate_private_key(ec.SECP256R1())
    assert TestClient(app).get("/api/goals").status_code == 401
    assert status(f"Bearer {token()}") == 200
    assert status("Bearer garbage") == 401
    assert status(f"Bearer {token(key=stranger)}") == 401
    assert status(f"Bearer {token(key='x' * 32, algorithm='HS256')}") == 401
    assert status(f"Bearer {token(aud='other')}") == 401
    assert status(f"Bearer {token(iss='other')}") == 401
    assert status(f"Bearer {token(exp=datetime.now(UTC) - timedelta(minutes=1))}") == 401


def test_auth_service_is_down(anna, auth_service, monkeypatch):
    def fail():
        raise jwt.PyJWKClientConnectionError("no connection")

    monkeypatch.setattr(auth_service, "fetch_data", fail)
    assert anna.get("/api/goals").status_code == 503


class FakeChannel:
    def __init__(self):
        self.done = []

    def basic_ack(self, tag):
        self.done.append("ack")

    def basic_reject(self, tag, requeue):
        self.done.append("requeue" if requeue else "drop")


def deliver(body: bytes) -> list[str]:
    channel = FakeChannel()
    events.on_user_deleted(channel, SimpleNamespace(delivery_tag=1), None, body)
    return channel.done


def test_deleted_user_loses_goals(anna):
    anna.post("/api/goals", json=SLIM)
    as_user(BOHDAN).post("/api/goals", json=HEALTH)
    event = json.dumps({"user_id": str(ANNA)}).encode()
    assert deliver(event) == ["ack"]
    assert deliver(event) == ["ack"]  # повторна доставка нічого не ламає
    with make_db() as db:
        assert db.scalars(select(Goal.user_id)).all() == [BOHDAN]


@pytest.mark.parametrize("body", [b"garbage", b"[]", b"{}", b'{"user_id": "x"}', b'{"user_id": null}'])
def test_broken_event_is_dropped(body):
    assert deliver(body) == ["drop"]


def test_metrics(anna):
    anna.get("/api/goals")
    assert 'http_requests_total{method="GET",path="/api/goals",status="200"}' in anna.get("/metrics").text
