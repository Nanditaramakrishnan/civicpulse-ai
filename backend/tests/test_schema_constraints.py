"""Database-level rules from step 3. These must hold even if API validation is bypassed."""

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from models import Response, Survey, User
from models.enums import SurveyStatus, UserRole


@pytest.fixture
def people(db):
    gov = User(name="Gov", email="gov@example.com", password_hash="x", role=UserRole.GOVERNMENT)
    citizen = User(name="Cit", email="cit@example.com", password_hash="x", role=UserRole.CITIZEN)
    db.add_all([gov, citizen])
    db.flush()
    return gov, citizen


@pytest.fixture
def survey(db, people):
    gov, _ = people
    survey = Survey(title="Park plan", description="Should we build a park?", creator=gov)
    db.add(survey)
    db.flush()
    return survey


def test_survey_status_defaults_to_draft(db, survey):
    db.refresh(survey)
    assert survey.status is SurveyStatus.DRAFT


def test_invalid_role_rejected(db):
    db.add(User(name="X", email="x@example.com", password_hash="x", role="banana"))
    with pytest.raises((IntegrityError, LookupError)):
        db.flush()


def test_one_response_per_citizen_per_survey(db, people, survey):
    _, citizen = people
    db.add(Response(survey=survey, citizen=citizen, response_text="first"))
    db.flush()
    db.add(Response(survey=survey, citizen=citizen, response_text="second"))
    with pytest.raises(IntegrityError, match="uq_responses_survey_id_citizen_id"):
        db.flush()


def test_deleting_survey_cascades_to_responses(db, people, survey):
    _, citizen = people
    db.add(Response(survey=survey, citizen=citizen, response_text="hi"))
    db.flush()
    db.delete(survey)
    db.flush()
    assert db.scalars(select(Response)).all() == []


def test_cannot_delete_user_who_owns_surveys(db, people, survey):
    gov, _ = people
    db.delete(gov)
    with pytest.raises(IntegrityError, match="surveys_created_by_fkey"):
        db.flush()
