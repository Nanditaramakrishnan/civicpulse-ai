"""Database rules for stored analysis runs."""

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from models import AnalysisReport, Survey
from models.enums import AnalysisErrorType, AnalysisPurpose, AnalysisStatus, SurveyStatus, UserRole
from tests.factories import make_user
from tests.test_report_schema import VALID as VALID_REPORT


@pytest.fixture
def gov(db):
    return make_user(db, email="gov@city.gov", role=UserRole.GOVERNMENT)


@pytest.fixture
def survey(db, gov):
    survey = Survey(title="T", description="D", status=SurveyStatus.CLOSED, creator=gov)
    db.add(survey)
    db.commit()
    return survey


def run(survey, **overrides) -> AnalysisReport:
    fields = dict(
        survey_id=survey.id,
        purpose=AnalysisPurpose.API,
        status=AnalysisStatus.SUCCEEDED,
        provider="anthropic",
        model="claude-opus-5-5",
        prompt_version="v1",
        schema_version="v1",
        response_ids=[1, 2, 3],
        response_count=3,
        input_hash="a" * 64,
        report=VALID_REPORT,
        raw_output="{...}",
        input_tokens=1200,
        output_tokens=800,
        latency_ms=9000,
    )
    fields.update(overrides)
    return AnalysisReport(**fields)


def test_successful_run_round_trips(db, survey):
    db.add(run(survey))
    db.commit()
    stored = db.scalar(select(AnalysisReport))
    assert stored.report["decision_signal"] == "proceed_with_changes"
    assert stored.response_ids == [1, 2, 3]
    assert stored.status is AnalysisStatus.SUCCEEDED


def test_failed_run_is_stored_with_error(db, survey):
    db.add(run(survey, status=AnalysisStatus.FAILED, report=None, error="schema validation failed",
               error_type=AnalysisErrorType.INVALID_OUTPUT))
    db.commit()
    assert db.scalar(select(AnalysisReport)).error == "schema validation failed"


@pytest.mark.parametrize(
    "overrides",
    [
        {"report": None},  # succeeded but no report
        {"error": "boom"},  # succeeded but has an error
        # failed but has a report and no error
        {"status": AnalysisStatus.FAILED, "error_type": AnalysisErrorType.PROVIDER_ERROR},
        # failed with no error
        {"status": AnalysisStatus.FAILED, "report": None, "error_type": AnalysisErrorType.PROVIDER_ERROR},
    ],
)
def test_outcome_must_match_status(db, survey, overrides):
    db.add(run(survey, **overrides))
    with pytest.raises(IntegrityError, match="outcome_matches_status"):
        db.flush()


@pytest.mark.parametrize(
    "overrides",
    [
        {"status": AnalysisStatus.FAILED, "report": None, "error": "x"},  # failure without a type
        {"error_type": AnalysisErrorType.TRANSIENT},  # success with an error type
    ],
)
def test_error_type_must_match_status(db, survey, overrides):
    db.add(run(survey, **overrides))
    with pytest.raises(IntegrityError, match="error_type_matches_status"):
        db.flush()


def test_transient_retries_default_to_empty_list(db, survey):
    db.add(run(survey))
    db.commit()
    assert db.scalar(select(AnalysisReport)).transient_retries == []


def test_reports_deleted_with_their_survey(db, survey):
    db.add(run(survey))
    db.commit()
    db.delete(survey)
    db.commit()
    assert db.scalars(select(AnalysisReport)).all() == []


def test_requester_deletion_keeps_report(db, survey):
    official = make_user(db, email="analyst@city.gov", role=UserRole.GOVERNMENT)
    db.add(run(survey, requested_by=official.id))
    db.commit()
    db.delete(official)
    db.commit()
    report = db.scalar(select(AnalysisReport))
    db.refresh(report)
    assert report.requested_by is None
