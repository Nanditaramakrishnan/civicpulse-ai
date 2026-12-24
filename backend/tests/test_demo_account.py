"""The shared demo account: reads like a government user, every write refused."""

import pytest
from sqlalchemy import func, select

from deps import DEMO_ALLOWED_WRITES
from main import app
from models import AnalysisReport, Survey, User
from models.enums import SurveyStatus, UserRole
from security import verify_password
from tests.factories import DEFAULT_PASSWORD, login, make_user

READ_ONLY = {"detail": "The demo account is read-only"}


@pytest.fixture
def demo(db):
    return make_user(db, email="demo@civicpulse.example", role=UserRole.GOVERNMENT, is_demo=True)


@pytest.fixture
def demo_headers(client, demo):
    return login(client, demo.email)


@pytest.fixture
def survey(db):
    owner = make_user(db, email="owner@city.gov", role=UserRole.GOVERNMENT)
    survey = Survey(title="Bike lanes", description="Add bike lanes on Main St.", status=SurveyStatus.OPEN, creator=owner)
    db.add(survey)
    db.commit()
    return survey


def _authenticated_write_routes():
    """Every (method, path) in the API that needs a login and is not a read."""
    for path, operations in app.openapi()["paths"].items():
        for method, operation in operations.items():
            if method.upper() not in {"GET", "HEAD", "OPTIONS"} and operation.get("security"):
                yield method.upper(), path


WRITE_ROUTES = sorted(_authenticated_write_routes())
REFUSED_ROUTES = [route for route in WRITE_ROUTES if route not in DEMO_ALLOWED_WRITES]


def test_write_routes_were_found():
    # Guards the parametrized test below against silently checking nothing.
    assert ("POST", "/surveys") in REFUSED_ROUTES
    assert ("DELETE", "/users/me") in REFUSED_ROUTES
    assert len(REFUSED_ROUTES) == len(WRITE_ROUTES) - 2


def test_only_analysis_and_decisions_are_allowed_and_both_exist():
    # A typo in the allow-list would silently allow nothing (or something else).
    assert DEMO_ALLOWED_WRITES == {("POST", "/surveys/{survey_id}/analysis"), ("POST", "/surveys/{survey_id}/decisions")}
    assert DEMO_ALLOWED_WRITES <= set(WRITE_ROUTES)


@pytest.mark.parametrize(("method", "path"), REFUSED_ROUTES)
def test_every_write_route_refuses_the_demo_account(client, demo_headers, survey, method, path):
    url = path.replace("{survey_id}", str(survey.id)).replace("{user_id}", "1")
    response = client.request(method, url, headers=demo_headers, json={})
    assert response.status_code == 403
    assert response.json() == READ_ONLY


def test_demo_account_can_log_in_and_read(client, demo_headers, survey):
    me = client.get("/users/me", headers=demo_headers)
    assert me.status_code == 200 and me.json()["is_demo"] is True
    assert client.get("/analytics/overview", headers=demo_headers).status_code == 200
    assert client.get(f"/surveys/{survey.id}", headers=demo_headers).status_code == 200
    assert client.get(f"/surveys/{survey.id}/analytics", headers=demo_headers).status_code == 200


def test_refused_writes_change_nothing(client, db, demo, demo_headers, survey):
    client.post(f"/surveys/{survey.id}/analysis", headers=demo_headers)
    client.delete(f"/surveys/{survey.id}", headers=demo_headers)
    client.post("/users/me/password", headers=demo_headers,
                json={"current_password": DEFAULT_PASSWORD, "new_password": "another-long-password"})
    client.delete("/users/me", headers=demo_headers)

    db.expire_all()
    assert db.get(Survey, survey.id) is not None
    assert db.scalar(select(func.count()).select_from(AnalysisReport)) == 0  # no AI call, no quota used
    assert db.get(User, demo.id) is not None
    assert verify_password(DEFAULT_PASSWORD, db.get(User, demo.id).password_hash)


def test_normal_accounts_are_not_demo_and_can_still_write(client, db, survey):
    response = client.post("/auth/register", json={"name": "Ann", "email": "ann@example.com", "password": DEFAULT_PASSWORD})
    assert response.json()["is_demo"] is False

    gov = make_user(db, email="real@city.gov", role=UserRole.GOVERNMENT)
    created = client.post("/surveys", headers=login(client, gov.email), json={"title": "Parks", "description": "More trees."})
    assert created.status_code == 201
