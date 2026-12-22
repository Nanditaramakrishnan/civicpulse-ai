"""Helpers for creating test data and logging in."""

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from models import User
from models.enums import UserRole
from services import users as user_service

DEFAULT_PASSWORD = "correct-horse-battery"


def make_user(
    db: Session,
    *,
    email: str,
    role: UserRole = UserRole.CITIZEN,
    name: str = "Test User",
    password: str = DEFAULT_PASSWORD,
    is_demo: bool = False,
) -> User:
    return user_service.create_user(db, name=name, email=email, password=password, role=role, is_demo=is_demo)


def login(client: TestClient, email: str, password: str = DEFAULT_PASSWORD) -> dict[str, str]:
    """Log in and return an Authorization header."""
    response = client.post("/auth/login", data={"username": email, "password": password})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}
