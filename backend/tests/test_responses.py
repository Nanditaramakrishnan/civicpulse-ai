from types import SimpleNamespace

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from database import engine
from models import Response
from models.enums import UserRole
from services import responses as response_service
from tests.factories import login, make_user


@pytest.fixture
def gov(db):
    return make_user(db, email="gov@city.gov", role=UserRole.GOVERNMENT)


@pytest.fixture
def citizen(db):
    return make_user(db, email="cit@example.com")


@pytest.fixture
def gov_headers(client, gov):
    return login(client, gov.email)


@pytest.fixture
def cit_headers(client, citizen):
    return login(client, citizen.email)


def make_survey(client, gov_headers, *statuses):
    survey = client.post(
        "/surveys", json={"title": "Bike lanes", "description": "Yes or no?"}, headers=gov_headers
    ).json()
    for s in statuses:
        assert client.post(f"/surveys/{survey['id']}/status", json={"status": s}, headers=gov_headers).status_code == 200
    return survey["id"]


def submit(client, headers, survey_id, text_="I support this."):
    return client.post(f"/surveys/{survey_id}/responses", json={"response_text": text_}, headers=headers)


# --- submit -------------------------------------------------------------------


def test_citizen_submits_to_open_survey(client, gov_headers, cit_headers):
    survey_id = make_survey(client, gov_headers, "open")
    response = submit(client, cit_headers, survey_id, "  Great idea  ")
    assert response.status_code == 201
    assert response.json()["response_text"] == "Great idea"
    assert "citizen_id" not in response.json()


def test_draft_survey_is_invisible_to_citizens(client, gov_headers, cit_headers):
    survey_id = make_survey(client, gov_headers)
    assert submit(client, cit_headers, survey_id).status_code == 404


def test_closed_survey_rejects_responses(client, gov_headers, cit_headers):
    survey_id = make_survey(client, gov_headers, "open", "closed")
    assert submit(client, cit_headers, survey_id).status_code == 409


def test_missing_survey_returns_404(client, cit_headers):
    assert submit(client, cit_headers, 999_999).status_code == 404


def test_one_response_per_citizen(client, gov_headers, cit_headers):
    survey_id = make_survey(client, gov_headers, "open")
    assert submit(client, cit_headers, survey_id).status_code == 201
    second = submit(client, cit_headers, survey_id, "Changed my mind")
    assert second.status_code == 409
    assert "edit your existing response" in second.json()["detail"]


def test_government_users_cannot_respond(client, gov_headers):
    survey_id = make_survey(client, gov_headers, "open")
    assert submit(client, gov_headers, survey_id).status_code == 403


@pytest.mark.parametrize("payload", [{"response_text": "   "}, {"response_text": "x" * 5001}, {}])
def test_invalid_response_text(client, gov_headers, cit_headers, payload):
    survey_id = make_survey(client, gov_headers, "open")
    response = client.post(f"/surveys/{survey_id}/responses", json=payload, headers=cit_headers)
    assert response.status_code == 422


# --- list (government) --------------------------------------------------------


def test_government_lists_responses_without_identities(client, db, gov_headers, cit_headers):
    survey_id = make_survey(client, gov_headers, "open")
    submit(client, cit_headers, survey_id, "First")
    other = make_user(db, email="other@example.com")
    submit(client, login(client, other.email), survey_id, "Second")

    response = client.get(f"/surveys/{survey_id}/responses", headers=gov_headers)
    assert response.status_code == 200
    rows = response.json()
    assert [r["response_text"] for r in rows] == ["First", "Second"]
    assert all("citizen_id" not in r for r in rows)


def test_citizens_cannot_list_responses(client, gov_headers, cit_headers):
    survey_id = make_survey(client, gov_headers, "open")
    assert client.get(f"/surveys/{survey_id}/responses", headers=cit_headers).status_code == 403


def test_list_for_missing_survey_is_404(client, gov_headers):
    assert client.get("/surveys/999999/responses", headers=gov_headers).status_code == 404


def test_list_only_the_requested_responses(client, db, gov_headers, cit_headers):
    survey_id = make_survey(client, gov_headers, "open")
    first = submit(client, cit_headers, survey_id, "First").json()["id"]
    second = submit(client, login(client, make_user(db, email="b@example.com").email), survey_id, "Second").json()["id"]
    submit(client, login(client, make_user(db, email="c@example.com").email), survey_id, "Third")
    other_survey = make_survey(client, gov_headers, "open")
    elsewhere = submit(client, cit_headers, other_survey, "Elsewhere").json()["id"]

    response = client.get(
        f"/surveys/{survey_id}/responses", params={"ids": [second, first, elsewhere, 999999]}, headers=gov_headers
    )
    assert response.status_code == 200
    # Only this survey's responses, in the usual order; unknown or other surveys' ids are ignored.
    assert [r["response_text"] for r in response.json()] == ["First", "Second"]


def test_requested_ids_are_capped(client, gov_headers):
    survey_id = make_survey(client, gov_headers, "open")
    response = client.get(f"/surveys/{survey_id}/responses", params={"ids": list(range(1, 502))}, headers=gov_headers)
    assert response.status_code == 422


# --- own response: read / edit / withdraw -------------------------------------


def test_read_my_response(client, gov_headers, cit_headers):
    survey_id = make_survey(client, gov_headers, "open")
    url = f"/surveys/{survey_id}/responses/me"
    assert client.get(url, headers=cit_headers).status_code == 404
    submit(client, cit_headers, survey_id, "Mine")
    assert client.get(url, headers=cit_headers).json()["response_text"] == "Mine"


def test_edit_my_response_while_open(client, gov_headers, cit_headers):
    survey_id = make_survey(client, gov_headers, "open")
    submit(client, cit_headers, survey_id, "Original")
    url = f"/surveys/{survey_id}/responses/me"
    response = client.put(url, json={"response_text": "Edited"}, headers=cit_headers)
    assert response.status_code == 200
    assert response.json()["response_text"] == "Edited"


def test_edit_without_existing_response_is_404(client, gov_headers, cit_headers):
    survey_id = make_survey(client, gov_headers, "open")
    url = f"/surveys/{survey_id}/responses/me"
    assert client.put(url, json={"response_text": "X"}, headers=cit_headers).status_code == 404


def test_cannot_edit_or_withdraw_after_close(client, gov_headers, cit_headers):
    survey_id = make_survey(client, gov_headers, "open")
    submit(client, cit_headers, survey_id, "Original")
    client.post(f"/surveys/{survey_id}/status", json={"status": "closed"}, headers=gov_headers)

    url = f"/surveys/{survey_id}/responses/me"
    assert client.put(url, json={"response_text": "Too late"}, headers=cit_headers).status_code == 409
    assert client.delete(url, headers=cit_headers).status_code == 409
    assert client.get(url, headers=cit_headers).json()["response_text"] == "Original"


def test_withdraw_then_resubmit(client, db, gov_headers, cit_headers):
    survey_id = make_survey(client, gov_headers, "open")
    submit(client, cit_headers, survey_id)
    assert client.delete(f"/surveys/{survey_id}/responses/me", headers=cit_headers).status_code == 204
    assert db.scalars(select(Response)).all() == []
    assert submit(client, cit_headers, survey_id).status_code == 201


# --- concurrency --------------------------------------------------------------


def test_close_waits_for_in_flight_submission():
    """A submission's FOR SHARE lock makes a concurrent 'close' wait.

    Uses two real connections with committed data (the rolled-back `db`
    fixture data is invisible to other connections), and cleans up after.
    """
    with engine.begin() as setup:
        gov_id = setup.execute(text(
            "INSERT INTO users (name, email, password_hash, role) "
            "VALUES ('G', 'lock-gov@city.gov', 'x', 'government') RETURNING id"
        )).scalar()
        survey_id = setup.execute(text(
            "INSERT INTO surveys (title, description, status, created_by) "
            "VALUES ('T', 'D', 'open', :g) RETURNING id"
        ), {"g": gov_id}).scalar()

    try:
        with engine.connect() as submitter, engine.connect() as closer:
            # The real service code takes the lock, as it would mid-submission.
            submit_session = Session(bind=submitter)
            response_service._lock_open_survey(
                submit_session, survey_id, SimpleNamespace(role=UserRole.CITIZEN)
            )

            closer.begin()
            closer.execute(text("SET LOCAL lock_timeout = '200ms'"))
            with pytest.raises(OperationalError, match="lock timeout"):
                closer.execute(
                    text("UPDATE surveys SET status = 'closed' WHERE id = :id"), {"id": survey_id}
                )
            closer.rollback()
            submit_session.rollback()
            submit_session.close()
    finally:
        with engine.begin() as cleanup:
            cleanup.execute(text("DELETE FROM surveys WHERE id = :id"), {"id": survey_id})
            cleanup.execute(text("DELETE FROM users WHERE id = :id"), {"id": gov_id})
