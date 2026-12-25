import itertools
import json
from collections import Counter

import pytest
from sqlalchemy import select

from deps import get_llm_provider
from llm.base import LLMProviderError, LLMTimeoutError
from llm.providers.fake import FakeProvider, build_fake_report
from llm.retry import LLMTransientError, TransientRetry
from main import app
from models import AnalysisReport, Response, Survey, User
from models.enums import AnalysisErrorType, AnalysisPurpose, AnalysisStatus, SurveyStatus, UserRole
from schemas.analysis import ADVISORY_NOTICE
from tests.factories import login, make_user

TEXTS = ["I support this, build it!", "Waste of money, I oppose it.", "When does construction start?"]


@pytest.fixture
def gov(db):
    return make_user(db, email="gov@city.gov", role=UserRole.GOVERNMENT)


@pytest.fixture
def gov_headers(client, gov):
    return login(client, gov.email)


def make_survey(db, gov, status=SurveyStatus.OPEN, texts=TEXTS):
    survey = Survey(title="Bike lanes", description="Add bike lanes on Main St.", status=status, creator=gov)
    db.add(survey)
    db.flush()
    for i, text in enumerate(texts):
        # These citizens never log in, so skip the (deliberately slow) bcrypt hash.
        citizen = User(name=f"C{i}", email=f"c{survey.id}-{i}@example.com", password_hash="x", role=UserRole.CITIZEN)
        db.add(citizen)
        db.flush()
        db.add(Response(survey_id=survey.id, citizen_id=citizen.id, response_text=text))
    db.commit()
    return survey


@pytest.fixture
def survey(db, gov):
    return make_survey(db, gov)


@pytest.fixture
def use_provider():
    """Swap the LLM provider for one request scenario."""

    def _use(provider):
        app.dependency_overrides[get_llm_provider] = lambda: provider
        return provider

    yield _use
    app.dependency_overrides.pop(get_llm_provider, None)


def url(survey_id, suffix=""):
    return f"/surveys/{survey_id}/analysis{suffix}"


def valid_report_for(db, survey_id):
    rows = db.scalars(select(Response).where(Response.survey_id == survey_id).order_by(Response.id)).all()
    return json.dumps(build_fake_report([(r.id, r.response_text) for r in rows]))


# --- success ------------------------------------------------------------------


def test_advisory_notice_reads_as_plain_language():
    # Shown to visitors on every report, so no field names like "decision_signal".
    assert "_" not in ADVISORY_NOTICE
    assert "The AI's signal is advisory only." in ADVISORY_NOTICE


def test_run_analysis_returns_and_stores_report(client, db, gov, gov_headers, survey):
    response = client.post(url(survey.id), headers=gov_headers)
    assert response.status_code == 201, response.text
    body = response.json()

    assert body["provider"] == "fake" and body["response_count"] == 3
    assert body["advisory_notice"] == ADVISORY_NOTICE
    labels = body["report"]["response_labels"]
    assert len(labels) == 3
    # Counts are computed from the labels, with every sentiment present.
    expected = Counter(l["sentiment"] for l in labels)
    assert body["sentiment_counts"] == {s: expected.get(s, 0) for s in ("positive", "negative", "neutral", "mixed")}

    [row] = db.scalars(select(AnalysisReport)).all()
    assert row.purpose is AnalysisPurpose.API and row.requested_by == gov.id
    assert row.status is AnalysisStatus.SUCCEEDED and row.transient_retries == []


_late = itertools.count()


def add_response(db, survey, text="Another view."):
    citizen = User(name="Late", email=f"late{next(_late)}@example.com", password_hash="x", role=UserRole.CITIZEN)
    db.add(citizen)
    db.flush()
    db.add(Response(survey_id=survey.id, citizen_id=citizen.id, response_text=text))
    db.commit()


def test_latest_analysis(client, db, gov_headers, survey):
    assert client.get(url(survey.id), headers=gov_headers).status_code == 404
    first = client.post(url(survey.id), headers=gov_headers).json()
    add_response(db, survey)  # new input, so the AI is called again
    second = client.post(url(survey.id), headers=gov_headers).json()
    latest = client.get(url(survey.id), headers=gov_headers).json()
    assert latest["id"] == second["id"] != first["id"]
    assert latest["reused"] is False


def test_closed_surveys_can_be_analysed(client, db, gov, gov_headers):
    closed = make_survey(db, gov, status=SurveyStatus.CLOSED)
    assert client.post(url(closed.id), headers=gov_headers).status_code == 201


def test_no_transaction_held_during_model_call(client, db, gov_headers, survey, use_provider):
    seen = {}

    class Spy(FakeProvider):
        def generate(self, **kwargs):
            seen["in_transaction"] = db.in_transaction()
            return super().generate(**kwargs)

    use_provider(Spy())
    assert client.post(url(survey.id), headers=gov_headers).status_code == 201
    assert seen["in_transaction"] is False


# --- permissions and input ----------------------------------------------------


def test_citizens_cannot_use_analysis(client, db, survey):
    citizen = make_user(db, email="nosy@example.com")
    headers = login(client, citizen.email)
    assert client.post(url(survey.id), headers=headers).status_code == 403
    assert client.get(url(survey.id), headers=headers).status_code == 403
    assert client.get(url(survey.id, "/runs"), headers=headers).status_code == 403


def test_any_government_user_can_analyse(client, db, survey):
    colleague = make_user(db, email="colleague@city.gov", role=UserRole.GOVERNMENT)
    assert client.post(url(survey.id), headers=login(client, colleague.email)).status_code == 201


def test_missing_survey_is_404(client, gov_headers):
    assert client.post(url(999999), headers=gov_headers).status_code == 404


def test_draft_survey_is_409(client, db, gov, gov_headers):
    draft = make_survey(db, gov, status=SurveyStatus.DRAFT, texts=[])
    assert client.post(url(draft.id), headers=gov_headers).status_code == 409


def test_survey_without_responses_is_422(client, db, gov, gov_headers):
    empty = make_survey(db, gov, texts=[])
    response = client.post(url(empty.id), headers=gov_headers)
    assert response.status_code == 422
    assert db.scalars(select(AnalysisReport)).all() == []  # nothing sent, nothing stored


# --- failures: every attempt stored, clear status codes -----------------------


def test_invalid_output_twice_is_502_and_both_attempts_stored(client, db, gov_headers, survey, use_provider):
    use_provider(FakeProvider(outputs=["{not json", "{}"]))
    response = client.post(url(survey.id), headers=gov_headers)
    assert response.status_code == 502
    assert len(response.json()["detail"]["run_ids"]) == 2

    runs = client.get(url(survey.id, "/runs"), headers=gov_headers).json()
    assert [(r["status"], r["error_type"]) for r in runs] == [("failed", "invalid_output")] * 2
    assert client.get(url(survey.id), headers=gov_headers).status_code == 404  # no report to show


def test_retry_after_invalid_output_succeeds(client, db, gov_headers, survey, use_provider):
    use_provider(FakeProvider(outputs=["{not json", valid_report_for(db, survey.id)]))
    assert client.post(url(survey.id), headers=gov_headers).status_code == 201
    runs = client.get(url(survey.id, "/runs"), headers=gov_headers).json()
    assert sorted(r["status"] for r in runs) == ["failed", "succeeded"]


def test_busy_provider_is_503_with_retry_after(client, db, gov_headers, survey, use_provider):
    retries = [TransientRetry(503, "busy", 2000), TransientRetry(503, "busy", 4000), TransientRetry(503, "busy", 0)]
    use_provider(FakeProvider(outputs=[LLMTransientError("gemini: provider busy", retries)]))
    response = client.post(url(survey.id), headers=gov_headers)
    assert response.status_code == 503
    assert response.headers["retry-after"] == "60"

    [row] = db.scalars(select(AnalysisReport)).all()
    assert row.error_type is AnalysisErrorType.TRANSIENT
    assert [r["status"] for r in row.transient_retries] == [503, 503, 503]
    [run] = client.get(url(survey.id, "/runs"), headers=gov_headers).json()
    assert run["transient_retry_count"] == 3


def test_timeout_is_503_recorded_as_transient_and_not_retried(client, db, gov_headers, survey, use_provider):
    provider = FakeProvider(outputs=[LLMTimeoutError("gemini: 504 DEADLINE_EXCEEDED")])
    use_provider(provider)
    response = client.post(url(survey.id), headers=gov_headers)
    assert response.status_code == 503 and response.headers["retry-after"] == "60"
    assert len(provider.calls) == 1  # officials are not kept waiting for a second slow try
    [row] = db.scalars(select(AnalysisReport)).all()
    assert row.error_type is AnalysisErrorType.TRANSIENT and "504" in row.error


def test_provider_error_is_502(client, gov_headers, survey, use_provider):
    use_provider(FakeProvider(outputs=[LLMProviderError("gemini: 401 invalid key")]))
    response = client.post(url(survey.id), headers=gov_headers)
    assert response.status_code == 502
    assert response.json()["detail"]["message"] == "The AI provider returned an error."


def test_unconfigured_provider_is_503(client, gov_headers, survey, monkeypatch):
    from llm.factory import LLMConfigError

    def broken():
        raise LLMConfigError("LLM_PROVIDER=gemini requires GEMINI_API_KEY in backend/.env")

    monkeypatch.setattr("deps.get_provider", broken)
    response = client.post(url(survey.id), headers=gov_headers)
    assert response.status_code == 503
    assert "not configured" in response.json()["detail"]


# --- evaluation runs stay out of the officials' view --------------------------


def test_evaluation_runs_hidden_from_api(client, db, gov_headers, survey):
    from services.analysis import analyze_survey

    analyze_survey(db, survey.id, None, FakeProvider(), purpose=AnalysisPurpose.EVALUATION)
    assert client.get(url(survey.id), headers=gov_headers).status_code == 404
    assert client.get(url(survey.id, "/runs"), headers=gov_headers).json() == []


# --- reuse of identical reports -----------------------------------------------


def test_identical_input_reuses_report_without_calling_ai(client, db, gov_headers, survey, use_provider):
    provider = use_provider(FakeProvider())
    first = client.post(url(survey.id), headers=gov_headers)
    second = client.post(url(survey.id), headers=gov_headers)

    assert first.status_code == 201 and first.json()["reused"] is False
    assert second.status_code == 200 and second.json()["reused"] is True
    assert second.json()["id"] == first.json()["id"]
    assert len(provider.calls) == 1  # the AI was called once
    assert len(db.scalars(select(AnalysisReport)).all()) == 1  # reuse stores nothing new


def test_changed_responses_are_not_reused(client, db, gov_headers, survey):
    first = client.post(url(survey.id), headers=gov_headers).json()
    db.execute(Response.__table__.update().where(Response.survey_id == survey.id).values(response_text="Edited."))
    db.commit()
    second = client.post(url(survey.id), headers=gov_headers)
    assert second.status_code == 201 and second.json()["id"] != first["id"]


def test_different_model_is_not_reused(client, gov_headers, survey, use_provider):
    use_provider(FakeProvider(model="fake-a"))
    first = client.post(url(survey.id), headers=gov_headers).json()
    use_provider(FakeProvider(model="fake-b"))
    second = client.post(url(survey.id), headers=gov_headers)
    assert second.status_code == 201 and second.json()["id"] != first["id"]


def test_failed_runs_are_not_reused(client, db, gov_headers, survey, use_provider):
    use_provider(FakeProvider(outputs=["{}", "{}"]))
    assert client.post(url(survey.id), headers=gov_headers).status_code == 502
    use_provider(FakeProvider())
    assert client.post(url(survey.id), headers=gov_headers).status_code == 201


def test_evaluation_runs_never_reuse(db, survey):
    from services.analysis import analyze_survey

    provider = FakeProvider()
    analyze_survey(db, survey.id, None, provider, purpose=AnalysisPurpose.EVALUATION)
    outcome = analyze_survey(db, survey.id, None, provider, purpose=AnalysisPurpose.EVALUATION)
    assert outcome.reused is False and len(provider.calls) == 2


def test_api_does_not_reuse_evaluation_runs(client, db, gov_headers, survey, use_provider):
    from services.analysis import analyze_survey

    analyze_survey(db, survey.id, None, FakeProvider(), purpose=AnalysisPurpose.EVALUATION)
    provider = use_provider(FakeProvider())
    assert client.post(url(survey.id), headers=gov_headers).status_code == 201
    assert len(provider.calls) == 1


# --- daily limit --------------------------------------------------------------


@pytest.fixture
def daily_limit():
    from deps import get_analysis_daily_limit

    def _set(limit):
        app.dependency_overrides[get_analysis_daily_limit] = lambda: limit

    yield _set
    app.dependency_overrides.pop(get_analysis_daily_limit, None)


def test_daily_limit_blocks_new_ai_calls_with_clear_error(client, db, gov_headers, survey, daily_limit, use_provider):
    daily_limit(1)
    assert client.post(url(survey.id), headers=gov_headers).status_code == 201
    add_response(db, survey)  # new input: would need a new AI call
    provider = use_provider(FakeProvider())

    response = client.post(url(survey.id), headers=gov_headers)
    assert response.status_code == 429
    detail = response.json()["detail"]
    assert "Daily analysis limit reached (1 AI runs per day)" in detail["message"]
    assert detail["limit"] == 1 and detail["resets_at"].endswith("00:00:00+00:00")
    assert 0 < int(response.headers["retry-after"]) <= 86_400
    assert provider.calls == []  # the AI was not called


def test_reuse_still_works_when_limit_reached(client, gov_headers, survey, daily_limit):
    daily_limit(1)
    first = client.post(url(survey.id), headers=gov_headers).json()
    again = client.post(url(survey.id), headers=gov_headers)
    assert again.status_code == 200 and again.json()["id"] == first["id"]


def test_every_attempt_counts_toward_limit(client, db, gov_headers, survey, daily_limit, use_provider):
    daily_limit(2)
    use_provider(FakeProvider(outputs=["{}", "{}"]))  # one request, two AI calls
    assert client.post(url(survey.id), headers=gov_headers).status_code == 502
    assert client.post(url(survey.id), headers=gov_headers).status_code == 429


def test_limit_counts_only_todays_api_runs(db, gov, survey):
    from datetime import UTC, datetime, timedelta

    from services.analysis import analyze_survey, runs_today

    analyze_survey(db, survey.id, None, FakeProvider(), purpose=AnalysisPurpose.EVALUATION)
    outcome = analyze_survey(db, survey.id, gov, FakeProvider())
    assert runs_today(db) == 1  # evaluation run not counted

    outcome.rows[0].created_at = datetime.now(UTC) - timedelta(days=1)
    db.commit()
    assert runs_today(db) == 0  # yesterday's run not counted


def test_no_limit_when_unset(client, db, gov_headers, survey, daily_limit):
    daily_limit(None)
    for i in range(3):
        add_response(db, survey, text=f"View number {i}.")
        assert client.post(url(survey.id), headers=gov_headers).status_code == 201


def test_limit_zero_disables_new_analyses(client, gov_headers, survey, daily_limit):
    daily_limit(0)
    assert client.post(url(survey.id), headers=gov_headers).status_code == 429


def test_daily_limit_setting_rejects_negative_values():
    from pydantic import ValidationError

    from config import Settings

    with pytest.raises(ValidationError):
        Settings(analysis_daily_limit=-1)
