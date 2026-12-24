"""Officials' final decisions on surveys."""

import pytest
from sqlalchemy import select

from llm.providers.fake import FakeProvider
from models import Response, Survey, SurveyDecision, User
from models.enums import SurveyStatus, UserRole
from services.analysis import analyze_survey
from tests.factories import login, make_user


@pytest.fixture
def gov(db):
    return make_user(db, email="gov@city.gov", role=UserRole.GOVERNMENT)


@pytest.fixture
def gov_headers(client, gov):
    return login(client, gov.email)


def make_survey(db, owner, status=SurveyStatus.OPEN, texts=("More buses, please.", "Parking costs too much.")):
    survey = Survey(title="Evening buses", description="Run buses until midnight.", status=status, creator=owner)
    db.add(survey)
    db.flush()
    for i, text in enumerate(texts):
        add_response(db, survey, text, f"c{survey.id}-{i}@example.com")
    db.commit()
    return survey


def add_response(db, survey, text, email):
    # These citizens never log in, so skip the (deliberately slow) bcrypt hash.
    citizen = User(name="C", email=email, password_hash="x", role=UserRole.CITIZEN)
    db.add(citizen)
    db.flush()
    db.add(Response(survey_id=survey.id, citizen_id=citizen.id, response_text=text))
    db.commit()


@pytest.fixture
def survey(db, gov):
    return make_survey(db, gov)


def decide(client, headers, survey, outcome="approve_with_changes", reason="Run the buses, but review parking charges."):
    return client.post(f"/surveys/{survey.id}/decisions", json={"outcome": outcome, "reason": reason}, headers=headers)


def test_owner_records_a_decision_based_on_the_current_report(client, db, gov, gov_headers, survey):
    report = analyze_survey(db, survey.id, gov, FakeProvider(), daily_limit=None).rows[-1]
    response = decide(client, gov_headers, survey)
    assert response.status_code == 201
    body = response.json()
    assert body["outcome"] == "approve_with_changes"
    assert body["reason"] == "Run the buses, but review parking charges."
    assert body["analysis_report_id"] == report.id
    assert body["report_was_current"] is True
    assert db.scalar(select(SurveyDecision.decided_by)) == gov.id


def test_a_decision_on_an_outdated_report_says_so(client, db, gov, gov_headers, survey):
    analyze_survey(db, survey.id, gov, FakeProvider(), daily_limit=None)
    add_response(db, survey, "A late answer after the report.", "late@example.com")
    body = decide(client, gov_headers, survey, "reject", "Too costly for now.").json()
    assert body["report_was_current"] is False


def test_a_decision_without_any_report_is_allowed(client, gov_headers, survey):
    body = decide(client, gov_headers, survey).json()
    assert body["analysis_report_id"] is None
    assert body["report_was_current"] is None


def test_every_decision_is_kept_and_the_newest_comes_first(client, gov_headers, survey):
    decide(client, gov_headers, survey, "approve", "Looks good.")
    decide(client, gov_headers, survey, "reject", "Changed my mind after the budget review.")
    listed = client.get(f"/surveys/{survey.id}/decisions", headers=gov_headers).json()
    assert [d["outcome"] for d in listed] == ["reject", "approve"]


def test_closed_surveys_can_be_decided_but_drafts_cannot(client, db, gov, gov_headers):
    assert decide(client, gov_headers, make_survey(db, gov, SurveyStatus.CLOSED)).status_code == 201
    draft = decide(client, gov_headers, make_survey(db, gov, SurveyStatus.DRAFT))
    assert draft.status_code == 409
    assert draft.json()["detail"] == "Publish the survey before recording a decision"


def test_only_the_owner_decides(client, db, survey):
    other = make_user(db, email="other@city.gov", role=UserRole.GOVERNMENT)
    refused = decide(client, login(client, other.email), survey)
    assert refused.status_code == 403
    citizen = make_user(db, email="citizen@example.com")
    assert decide(client, login(client, citizen.email), survey).status_code == 403
    assert db.scalar(select(SurveyDecision)) is None


def test_officials_can_read_decisions_but_citizens_cannot(client, db, gov_headers, survey):
    decide(client, gov_headers, survey)
    other = make_user(db, email="other@city.gov", role=UserRole.GOVERNMENT)
    assert client.get(f"/surveys/{survey.id}/decisions", headers=login(client, other.email)).status_code == 200
    citizen = make_user(db, email="citizen@example.com")
    assert client.get(f"/surveys/{survey.id}/decisions", headers=login(client, citizen.email)).status_code == 403


@pytest.mark.parametrize(
    "payload",
    [
        {"outcome": "maybe", "reason": "Unsure."},
        {"outcome": "approve", "reason": "   "},
        {"outcome": "approve", "reason": "x" * 501},
        {"outcome": "approve"},
    ],
)
def test_invalid_decisions_are_refused(client, gov_headers, survey, payload):
    assert client.post(f"/surveys/{survey.id}/decisions", json=payload, headers=gov_headers).status_code == 422


def test_unknown_survey(client, gov_headers):
    assert client.post("/surveys/999999/decisions", json={"outcome": "approve", "reason": "x"}, headers=gov_headers).status_code == 404
    assert client.get("/surveys/999999/decisions", headers=gov_headers).status_code == 404


def test_deleting_a_report_keeps_the_decision(client, db, gov, gov_headers, survey):
    report = analyze_survey(db, survey.id, gov, FakeProvider(), daily_limit=None).rows[-1]
    decision_id = decide(client, gov_headers, survey).json()["id"]
    db.delete(report)
    db.commit()
    db.expire_all()
    kept = db.get(SurveyDecision, decision_id)
    assert kept is not None and kept.analysis_report_id is None
