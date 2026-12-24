"""The demo official may analyse and decide on its own surveys, and nothing else."""

from datetime import datetime

import pytest
from sqlalchemy import func, select

from deps import get_analysis_daily_limit, get_llm_provider
from llm.providers.fake import FakeProvider
from main import app
from models import AnalysisReport, Response, Survey, SurveyDecision, User
from models.enums import SurveyStatus, UserRole
from services import analysis as analysis_service
from tests.factories import login, make_user


@pytest.fixture(autouse=True)
def fake_ai_and_limit():
    limit = {"value": 3}
    app.dependency_overrides[get_llm_provider] = lambda: FakeProvider()
    app.dependency_overrides[get_analysis_daily_limit] = lambda: limit["value"]
    yield limit
    app.dependency_overrides.pop(get_llm_provider, None)
    app.dependency_overrides.pop(get_analysis_daily_limit, None)


def make_survey(db, owner, title="Holiday rentals"):
    survey = Survey(title=title, description="Limit rentals to 90 nights.", status=SurveyStatus.OPEN, creator=owner)
    db.add(survey)
    db.flush()
    for i, text in enumerate(["Good for renters.", "Hurts tourism."]):
        citizen = User(name="C", email=f"c{survey.id}-{i}@example.com", password_hash="x", role=UserRole.CITIZEN)
        db.add(citizen)
        db.flush()
        db.add(Response(survey_id=survey.id, citizen_id=citizen.id, response_text=text))
    db.commit()
    return survey


@pytest.fixture
def demo(db):
    return make_user(db, email="demo@civicpulse.example", role=UserRole.GOVERNMENT, is_demo=True)


@pytest.fixture
def demo_headers(client, demo):
    return login(client, demo.email)


@pytest.fixture
def demo_survey(db, demo):
    return make_survey(db, demo)


@pytest.fixture
def real_survey(db):
    return make_survey(db, make_user(db, email="official@city.gov", role=UserRole.GOVERNMENT), title="Real survey")


def reports(db):
    return db.scalar(select(func.count()).select_from(AnalysisReport))


# ---------------------------------------------------------------- analysis


def test_demo_official_analyses_its_own_survey(client, db, demo_headers, demo_survey):
    response = client.post(f"/surveys/{demo_survey.id}/analysis", headers=demo_headers)
    assert response.status_code == 201
    assert response.json()["report"]["response_labels"]
    assert reports(db) == 1


def test_demo_official_cannot_analyse_other_surveys(client, db, demo_headers, real_survey):
    refused = client.post(f"/surveys/{real_survey.id}/analysis", headers=demo_headers)
    assert refused.status_code == 403
    assert refused.json()["detail"] == "The demo account can only analyse demo surveys"
    assert reports(db) == 0  # no AI call, no quota used


def test_demo_official_shares_the_daily_limit(client, db, demo_headers, demo_survey, fake_ai_and_limit):
    fake_ai_and_limit["value"] = 1
    assert client.post(f"/surveys/{demo_survey.id}/analysis", headers=demo_headers).status_code == 201
    # Unchanged responses reuse the report without an AI call, even at the limit.
    assert client.post(f"/surveys/{demo_survey.id}/analysis", headers=demo_headers).status_code == 200
    db.add(Response(survey_id=demo_survey.id, citizen_id=make_user(db, email="late@example.com").id, response_text="Late."))
    db.commit()
    limited = client.post(f"/surveys/{demo_survey.id}/analysis", headers=demo_headers)
    assert limited.status_code == 429
    assert limited.json()["detail"]["limit"] == 1


def test_a_second_analysis_of_the_same_survey_waits_for_the_first(client, db, demo_headers, demo_survey):
    with analysis_service.one_at_a_time(demo_survey.id):  # as if a request were still running
        busy = client.post(f"/surveys/{demo_survey.id}/analysis", headers=demo_headers)
    assert busy.status_code == 409
    assert "already being analysed" in busy.json()["detail"]
    assert reports(db) == 0
    # Once it's done, the survey can be analysed again.
    assert client.post(f"/surveys/{demo_survey.id}/analysis", headers=demo_headers).status_code == 201


def test_the_lock_is_released_when_an_analysis_fails(client, demo_headers, demo_survey, fake_ai_and_limit):
    fake_ai_and_limit["value"] = 0
    assert client.post(f"/surveys/{demo_survey.id}/analysis", headers=demo_headers).status_code == 429
    fake_ai_and_limit["value"] = 3
    assert client.post(f"/surveys/{demo_survey.id}/analysis", headers=demo_headers).status_code == 201


# ---------------------------------------------------------------- decisions


def test_demo_official_decides_on_its_own_survey(client, db, demo_headers, demo_survey):
    decided = client.post(
        f"/surveys/{demo_survey.id}/decisions",
        json={"outcome": "approve_with_changes", "reason": "Allow 120 nights for owner-occupied homes."},
        headers=demo_headers,
    )
    assert decided.status_code == 201
    assert db.scalar(select(func.count()).select_from(SurveyDecision)) == 1


def test_demo_official_cannot_decide_on_other_surveys(client, db, demo_headers, real_survey):
    refused = client.post(f"/surveys/{real_survey.id}/decisions", json={"outcome": "reject", "reason": "No."}, headers=demo_headers)
    assert refused.status_code == 403
    assert db.scalar(select(func.count()).select_from(SurveyDecision)) == 0


@pytest.mark.parametrize(
    ("reason", "message"),
    [("Details at www.example.org", "Links and email addresses"), ("This is bullshit.", "keep it civil")],
)
def test_demo_reasons_follow_the_visitor_rules(client, demo_headers, demo_survey, reason, message):
    refused = client.post(f"/surveys/{demo_survey.id}/decisions", json={"outcome": "reject", "reason": reason}, headers=demo_headers)
    assert refused.status_code == 422
    assert message in refused.json()["detail"]


def test_real_officials_reasons_are_not_filtered(client, db, real_survey):
    owner = db.get(User, real_survey.created_by)
    response = client.post(
        f"/surveys/{real_survey.id}/decisions",
        json={"outcome": "approve", "reason": "See the budget at www.example.org."},
        headers=login(client, owner.email),
    )
    assert response.status_code == 201


# ---------------------------------------------------------------- usage


def test_quota_shows_what_is_left_today(client, demo_headers, demo_survey):
    before = client.get("/analysis/quota", headers=demo_headers).json()
    assert (before["limit"], before["used"], before["remaining"]) == (3, 0, 3)
    resets = datetime.fromisoformat(before["resets_at"])
    assert (resets.hour, resets.minute, resets.utcoffset().total_seconds()) == (0, 0, 0)

    client.post(f"/surveys/{demo_survey.id}/analysis", headers=demo_headers)
    after = client.get("/analysis/quota", headers=demo_headers).json()
    assert (after["used"], after["remaining"]) == (1, 2)


def test_quota_without_a_limit(client, demo_headers, fake_ai_and_limit):
    fake_ai_and_limit["value"] = None
    body = client.get("/analysis/quota", headers=demo_headers).json()
    assert body["limit"] is None and body["remaining"] is None


def test_citizens_cannot_see_the_quota(client, db):
    citizen = make_user(db, email="citizen@example.com")
    assert client.get("/analysis/quota", headers=login(client, citizen.email)).status_code == 403
