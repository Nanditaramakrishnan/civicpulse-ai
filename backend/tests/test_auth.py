from datetime import timedelta

import pytest

from models import User
from models.enums import UserRole
from security import create_access_token
from tests.factories import DEFAULT_PASSWORD, login, make_user

SIGNUP = {"name": "Ada", "email": "Ada@Example.com", "password": DEFAULT_PASSWORD}


def test_register_creates_citizen_and_hides_password(client, db):
    response = client.post("/auth/register", json=SIGNUP)
    assert response.status_code == 201
    body = response.json()
    assert body["role"] == "citizen"
    assert body["email"] == "ada@example.com"  # normalized to lowercase
    assert "password" not in body and "password_hash" not in body

    stored = db.get(User, body["id"])
    assert stored.password_hash != DEFAULT_PASSWORD
    assert stored.password_hash.startswith("$2")  # bcrypt


def test_register_cannot_choose_role(client):
    response = client.post("/auth/register", json={**SIGNUP, "role": "government"})
    assert response.status_code == 422


def test_register_duplicate_email_is_case_insensitive(client):
    assert client.post("/auth/register", json=SIGNUP).status_code == 201
    response = client.post("/auth/register", json={**SIGNUP, "email": "ADA@example.com"})
    assert response.status_code == 409


@pytest.mark.parametrize(
    "password",
    ["short", "é" * 37],  # too short; 37 chars but 74 bytes (over bcrypt's 72-byte limit)
)
def test_register_rejects_bad_passwords(client, password):
    response = client.post("/auth/register", json={**SIGNUP, "password": password})
    assert response.status_code == 422


def test_login_returns_working_token(client, db):
    make_user(db, email="ada@example.com")
    headers = login(client, "ADA@example.com")  # email matching is case-insensitive
    me = client.get("/users/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["email"] == "ada@example.com"


@pytest.mark.parametrize(
    ("email", "password"),
    [("ada@example.com", "wrong-password"), ("nobody@example.com", DEFAULT_PASSWORD)],
)
def test_login_failures_look_identical(client, db, email, password):
    make_user(db, email="ada@example.com")
    response = client.post("/auth/login", data={"username": email, "password": password})
    assert response.status_code == 401
    assert response.json()["detail"] == "Incorrect email or password"


def test_protected_route_requires_token(client):
    assert client.get("/users/me").status_code == 401


@pytest.mark.parametrize(
    "token",
    [
        "not-a-jwt",
        create_access_token(1, expires_delta=timedelta(minutes=-1)),  # expired
    ],
)
def test_invalid_or_expired_token_rejected(client, token):
    response = client.get("/users/me", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401


def test_token_signed_with_other_key_rejected(client, db, monkeypatch):
    user = make_user(db, email="ada@example.com")
    from config import get_settings

    real = get_settings()
    forged_settings = real.model_copy(update={"jwt_secret_key": type(real.jwt_secret_key)("x" * 40)})
    monkeypatch.setattr("security.get_settings", lambda: forged_settings)
    forged = create_access_token(user.id)
    monkeypatch.undo()

    response = client.get("/users/me", headers={"Authorization": f"Bearer {forged}"})
    assert response.status_code == 401


def test_token_for_deleted_user_rejected(client, db):
    make_user(db, email="ada@example.com")
    headers = login(client, "ada@example.com")
    assert client.delete("/users/me", headers=headers).status_code == 204
    assert client.get("/users/me", headers=headers).status_code == 401


def test_role_change_takes_effect_without_new_token(client, db):
    user = make_user(db, email="ada@example.com")
    headers = login(client, "ada@example.com")
    assert client.get("/users", headers=headers).status_code == 403

    user.role = UserRole.GOVERNMENT
    db.commit()
    assert client.get("/users", headers=headers).status_code == 200
