import contextlib

import pytest
from sqlalchemy import select

from models import Response, Survey, User
from models.enums import UserRole
from scripts import create_government_user
from tests.factories import DEFAULT_PASSWORD, login, make_user


@pytest.fixture
def citizen(db):
    return make_user(db, email="cit@example.com", name="Cit")


@pytest.fixture
def gov(db):
    return make_user(db, email="gov@example.com", name="Gov", role=UserRole.GOVERNMENT)


def test_update_my_name(client, citizen):
    headers = login(client, citizen.email)
    response = client.patch("/users/me", json={"name": "  New Name  "}, headers=headers)
    assert response.status_code == 200
    assert response.json()["name"] == "New Name"


def test_cannot_change_role_via_update(client, citizen):
    headers = login(client, citizen.email)
    response = client.patch("/users/me", json={"name": "X", "role": "government"}, headers=headers)
    assert response.status_code == 422


def test_change_password(client, citizen):
    headers = login(client, citizen.email)
    bad = client.post(
        "/users/me/password",
        json={"current_password": "wrong-password", "new_password": "brand-new-pass"},
        headers=headers,
    )
    assert bad.status_code == 400

    ok = client.post(
        "/users/me/password",
        json={"current_password": DEFAULT_PASSWORD, "new_password": "brand-new-pass"},
        headers=headers,
    )
    assert ok.status_code == 204
    login(client, citizen.email, "brand-new-pass")


def test_delete_citizen_also_deletes_their_responses(client, db, citizen, gov):
    survey = Survey(title="T", description="D", creator=gov)
    db.add(survey)
    db.add(Response(survey=survey, citizen=citizen, response_text="hi"))
    db.commit()

    headers = login(client, citizen.email)
    assert client.delete("/users/me", headers=headers).status_code == 204
    assert db.scalars(select(Response)).all() == []
    assert db.get(Survey, survey.id) is not None


def test_government_user_with_surveys_cannot_delete_account(client, db, gov):
    db.add(Survey(title="T", description="D", creator=gov))
    db.commit()
    headers = login(client, gov.email)
    assert client.delete("/users/me", headers=headers).status_code == 409


def test_list_users_is_government_only(client, citizen, gov):
    assert client.get("/users", headers=login(client, citizen.email)).status_code == 403

    response = client.get("/users?role=citizen", headers=login(client, gov.email))
    assert response.status_code == 200
    assert [u["email"] for u in response.json()] == [citizen.email]


def test_citizen_can_only_view_self(client, citizen, gov):
    headers = login(client, citizen.email)
    assert client.get(f"/users/{citizen.id}", headers=headers).status_code == 200
    assert client.get(f"/users/{gov.id}", headers=headers).status_code == 403


def test_government_can_view_any_user(client, citizen, gov):
    headers = login(client, gov.email)
    assert client.get(f"/users/{citizen.id}", headers=headers).status_code == 200
    assert client.get("/users/999999", headers=headers).status_code == 404


# --- create_government_user script -------------------------------------------


def run_script(db, argv, passwords):
    answers = iter(passwords)

    # Like the real SessionLocal, the session is closed when the script's `with` block
    # ends, which detaches everything loaded through it.
    @contextlib.contextmanager
    def closing_session():
        try:
            yield db
        finally:
            db.close()

    return create_government_user.main(argv, session_factory=closing_session, prompt=lambda _: next(answers))


def test_script_creates_government_user(db, capsys):
    code = run_script(
        db, ["--name", "Jane", "--email", "Jane@City.gov"], [DEFAULT_PASSWORD, DEFAULT_PASSWORD]
    )
    assert code == 0
    user = db.scalar(select(User).where(User.email == "jane@city.gov"))
    assert user.role is UserRole.GOVERNMENT
    out = capsys.readouterr().out
    assert f"Created government user id={user.id} email=jane@city.gov" in out
    assert DEFAULT_PASSWORD not in out


def test_script_rejects_mismatched_passwords(db):
    code = run_script(db, ["--name", "J", "--email", "j@city.gov"], [DEFAULT_PASSWORD, "different"])
    assert code == 1
    assert db.scalar(select(User).where(User.email == "j@city.gov")) is None


def test_script_rejects_duplicate_email(db, citizen):
    code = run_script(db, ["--name", "J", "--email", citizen.email], [DEFAULT_PASSWORD] * 2)
    assert code == 1
