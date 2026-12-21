"""The fake provider must never reach production or count in the evaluation."""

from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from config import Settings
from evaluation.data import FakeProviderNotAllowedError, ensure_real_provider, evaluation_runs
from llm.providers.fake import FakeProvider
from models import AnalysisReport, Survey
from models.enums import AnalysisPurpose, AnalysisStatus, SurveyStatus, UserRole
from tests.factories import make_user
from tests.test_report_schema import VALID as VALID_REPORT

# --- production startup guard -------------------------------------------------


def test_production_refuses_fake_provider():
    with pytest.raises(ValidationError, match="LLM_PROVIDER=fake is not allowed"):
        Settings(app_env="production", llm_provider="fake")


@pytest.mark.parametrize("provider", ["gemini", "ollama", "anthropic"])
def test_production_accepts_real_providers(provider):
    assert Settings(app_env="production", llm_provider=provider).llm_provider == provider


@pytest.mark.parametrize("env", ["development", "test"])
def test_fake_provider_allowed_outside_production(env):
    assert Settings(app_env=env, llm_provider="fake").llm_provider == "fake"


# --- evaluation guard ---------------------------------------------------------


def test_evaluation_refuses_to_start_with_fake_provider():
    with pytest.raises(FakeProviderNotAllowedError):
        ensure_real_provider(FakeProvider())
    ensure_real_provider(SimpleNamespace(name="gemini"))  # real providers pass


def test_evaluation_ignores_fake_and_api_runs(db):
    gov = make_user(db, email="gov@city.gov", role=UserRole.GOVERNMENT)
    survey = Survey(title="T", description="D", status=SurveyStatus.CLOSED, creator=gov)
    db.add(survey)
    db.commit()

    def run(provider, purpose):
        return AnalysisReport(
            survey_id=survey.id, purpose=purpose, status=AnalysisStatus.SUCCEEDED,
            provider=provider, model=f"{provider}-model", prompt_version="v1", schema_version="v1",
            response_ids=[1, 2, 3], response_count=3, input_hash="a" * 64, report=VALID_REPORT,
        )

    db.add_all([
        run("gemini", AnalysisPurpose.EVALUATION),  # counted
        run("fake", AnalysisPurpose.EVALUATION),  # excluded: fake provider
        run("gemini", AnalysisPurpose.API),  # excluded: not an evaluation run
        run("ollama", AnalysisPurpose.EVALUATION),  # counted
    ])
    db.commit()

    assert [r.provider for r in evaluation_runs(db)] == ["gemini", "ollama"]
    assert evaluation_runs(db, survey_id=survey.id + 1) == []


def test_settings_errors_never_echo_secret_values():
    with pytest.raises(ValidationError) as exc:
        Settings(app_env="production", llm_provider="fake", db_password="super-secret-pw")
    assert "super-secret-pw" not in str(exc.value)
    assert "input_value" not in str(exc.value)
