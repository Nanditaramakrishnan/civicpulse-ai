import pytest
from sqlalchemy import text
from sqlalchemy.orm.attributes import set_committed_value

from models import Response, Survey
from models.enums import SurveyStatus, UserRole
from services import surveys as survey_service
from tests.factories import login, make_user

NEW_SURVEY = {
    "title": "New bike lanes on Main St",
    "description": "Should the city add protected bike lanes?",
    "policy_context": "Budget: $2M. Removes 40 parking spaces.",
}


@pytest.fixture
def gov(db):
    return make_user(db, email="gov@city.gov", role=UserRole.GOVERNMENT)


@pytest.fixture
def other_gov(db):
    return make_user(db, email="other@city.gov", role=UserRole.GOVERNMENT)


@pytest.fixture
def citizen(db):
    return make_user(db, email="cit@example.com")


def create(client, headers, **overrides):
    response = client.post("/surveys", json={**NEW_SURVEY, **overrides}, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def set_status(client, headers, survey_id, new_status):
    return client.post(f"/surveys/{survey_id}/status", json={"status": new_status}, headers=headers)


# --- create -------------------------------------------------------------------


def test_government_creates_draft_owned_by_them(client, gov):
    body = create(client, login(client, gov.email))
    assert body["status"] == "draft"
    assert body["created_by"] == gov.id


def test_citizen_cannot_create_survey(client, citizen):
    response = client.post("/surveys", json=NEW_SURVEY, headers=login(client, citizen.email))
    assert response.status_code == 403


@pytest.mark.parametrize("field", ["status", "created_by"])
def test_create_rejects_server_controlled_fields(client, gov, field):
    value = "open" if field == "status" else 999
    response = client.post(
        "/surveys", json={**NEW_SURVEY, field: value}, headers=login(client, gov.email)
    )
    assert response.status_code == 422


def test_create_requires_title(client, gov):
    response = client.post(
        "/surveys", json={**NEW_SURVEY, "title": "   "}, headers=login(client, gov.email)
    )
    assert response.status_code == 422


# --- visibility ---------------------------------------------------------------


def test_citizens_never_see_drafts(client, gov, citizen):
    gov_headers = login(client, gov.email)
    draft = create(client, gov_headers, title="Draft")
    opened = create(client, gov_headers, title="Open")
    set_status(client, gov_headers, opened["id"], "open")

    cit_headers = login(client, citizen.email)
    titles = [s["title"] for s in client.get("/surveys", headers=cit_headers).json()]
    assert titles == ["Open"]
    # 404, not 403: don't reveal that the draft exists.
    assert client.get(f"/surveys/{draft['id']}", headers=cit_headers).status_code == 404
    assert client.get(f"/surveys/{opened['id']}", headers=cit_headers).status_code == 200


def test_list_filters_by_status_and_mine(client, gov, other_gov):
    gov_headers = login(client, gov.email)
    mine = create(client, gov_headers, title="Mine")
    set_status(client, gov_headers, mine["id"], "open")
    create(client, login(client, other_gov.email), title="Theirs")

    open_titles = [s["title"] for s in client.get("/surveys?status=open", headers=gov_headers).json()]
    assert open_titles == ["Mine"]
    mine_titles = [s["title"] for s in client.get("/surveys?mine=true", headers=gov_headers).json()]
    assert mine_titles == ["Mine"]


def test_list_requires_login(client):
    assert client.get("/surveys").status_code == 401


# --- update -------------------------------------------------------------------


def test_owner_can_partially_update_draft(client, gov):
    headers = login(client, gov.email)
    survey = create(client, headers)
    response = client.patch(f"/surveys/{survey['id']}", json={"title": "Renamed"}, headers=headers)
    assert response.status_code == 200
    assert response.json()["title"] == "Renamed"
    assert response.json()["description"] == NEW_SURVEY["description"]


def test_policy_context_can_be_cleared(client, gov):
    headers = login(client, gov.email)
    survey = create(client, headers)
    response = client.patch(f"/surveys/{survey['id']}", json={"policy_context": None}, headers=headers)
    assert response.json()["policy_context"] is None


@pytest.mark.parametrize("payload", [{}, {"title": None}, {"status": "open"}])
def test_update_rejects_invalid_payloads(client, gov, payload):
    headers = login(client, gov.email)
    survey = create(client, headers)
    assert client.patch(f"/surveys/{survey['id']}", json=payload, headers=headers).status_code == 422


def test_only_owner_can_update(client, gov, other_gov):
    survey = create(client, login(client, gov.email))
    response = client.patch(
        f"/surveys/{survey['id']}", json={"title": "Hijack"}, headers=login(client, other_gov.email)
    )
    assert response.status_code == 403


def test_open_survey_cannot_be_edited(client, gov):
    headers = login(client, gov.email)
    survey = create(client, headers)
    set_status(client, headers, survey["id"], "open")
    response = client.patch(f"/surveys/{survey['id']}", json={"title": "Changed"}, headers=headers)
    assert response.status_code == 409


# --- status lifecycle ---------------------------------------------------------


def test_full_lifecycle(client, gov):
    headers = login(client, gov.email)
    survey = create(client, headers)
    assert set_status(client, headers, survey["id"], "open").json()["status"] == "open"
    assert set_status(client, headers, survey["id"], "closed").json()["status"] == "closed"


@pytest.mark.parametrize(
    ("path", "target"),
    [
        ([], "closed"),  # draft -> closed (must open first)
        ([], "draft"),  # draft -> draft
        (["open"], "draft"),  # open -> draft (no going back)
        (["open", "closed"], "open"),  # closed -> open (closed is final)
    ],
)
def test_invalid_transitions_rejected(client, gov, path, target):
    headers = login(client, gov.email)
    survey = create(client, headers)
    for step in path:
        assert set_status(client, headers, survey["id"], step).status_code == 200
    response = set_status(client, headers, survey["id"], target)
    assert response.status_code == 409


def test_only_owner_can_change_status(client, gov, other_gov):
    survey = create(client, login(client, gov.email))
    response = set_status(client, login(client, other_gov.email), survey["id"], "open")
    assert response.status_code == 403


def test_concurrent_status_change_loses_cleanly(db, gov):
    """Simulates two requests racing: ours read 'open', but another already closed it."""
    survey = survey_service.create_survey(db, gov, title="T", description="D", policy_context=None)
    survey_service.change_status(db, survey, SurveyStatus.OPEN)

    # Another request closes it and commits...
    db.execute(text("UPDATE surveys SET status = 'closed' WHERE id = :id"), {"id": survey.id})
    db.commit()
    # ...but our request had already read it as 'open' (a stale in-memory copy).
    set_committed_value(survey, "status", SurveyStatus.OPEN)

    with pytest.raises(survey_service.InvalidTransitionError):
        survey_service.change_status(db, survey, SurveyStatus.CLOSED)
    assert survey.status is SurveyStatus.CLOSED  # refreshed to the real value


# --- delete -------------------------------------------------------------------


def test_owner_can_delete_draft(client, gov):
    headers = login(client, gov.email)
    survey = create(client, headers)
    assert client.delete(f"/surveys/{survey['id']}", headers=headers).status_code == 204
    assert client.get(f"/surveys/{survey['id']}", headers=headers).status_code == 404


def test_opened_survey_cannot_be_deleted(client, db, gov, citizen):
    headers = login(client, gov.email)
    survey = create(client, headers)
    set_status(client, headers, survey["id"], "open")
    db.add(Response(survey_id=survey["id"], citizen_id=citizen.id, response_text="Yes please"))
    db.commit()

    assert client.delete(f"/surveys/{survey['id']}", headers=headers).status_code == 409
    assert db.get(Survey, survey["id"]) is not None


def test_only_owner_can_delete(client, gov, other_gov):
    survey = create(client, login(client, gov.email))
    response = client.delete(f"/surveys/{survey['id']}", headers=login(client, other_gov.email))
    assert response.status_code == 403
