"""Run and store AI analyses of a survey."""

import threading
from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from llm.analyzer import AnalysisAttempt, AnalysisResult, PreparedAnalysis, prepare_analysis, run_prepared
from llm.base import LLMProvider
from llm.prompt import PROMPT_VERSION, ResponseInput, SurveyInput
from models import AnalysisReport, Response, Survey, User
from models.enums import AnalysisPurpose, AnalysisStatus, SurveyStatus
from schemas.report import SCHEMA_VERSION, Sentiment
from services.surveys import SurveyNotFoundError, get_visible_survey


class SurveyNotAnalysableError(Exception):
    pass


class DailyLimitReachedError(Exception):
    def __init__(self, limit: int, resets_at: datetime):
        super().__init__(
            f"Daily analysis limit reached ({limit} AI runs per day). "
            f"It resets at 00:00 UTC ({resets_at.isoformat()})."
        )
        self.limit = limit
        self.resets_at = resets_at


@dataclass
class AnalysisOutcome:
    rows: list[AnalysisReport]  # stored attempts (or the single reused report)
    reused: bool = False


def _to_row(result: AnalysisResult, attempt: AnalysisAttempt, survey_id: int, user: User | None, purpose: AnalysisPurpose) -> AnalysisReport:
    output = attempt.output
    return AnalysisReport(
        survey_id=survey_id,
        requested_by=user.id if user else None,
        purpose=purpose,
        status=AnalysisStatus.SUCCEEDED if attempt.succeeded else AnalysisStatus.FAILED,
        provider=result.provider,
        model=attempt.model,
        prompt_version=result.prompt_version,
        schema_version=result.schema_version,
        response_ids=result.response_ids,
        response_count=len(result.response_ids),
        input_hash=result.input_hash,
        report=attempt.report.model_dump(mode="json") if attempt.report else None,
        raw_output=output.text if output else None,
        error=attempt.error,
        error_type=attempt.error_type,
        stop_reason=output.stop_reason if output else None,
        input_tokens=output.input_tokens if output else None,
        output_tokens=output.output_tokens if output else None,
        latency_ms=attempt.latency_ms,
        transient_retries=[asdict(r) for r in attempt.transient_retries],
    )


def find_reusable_report(
    db: Session, input_hash: str, provider: LLMProvider, prompt_version: str = PROMPT_VERSION
) -> AnalysisReport | None:
    """A previous successful API report for byte-identical input from the same provider and model."""
    return db.scalar(
        select(AnalysisReport)
        .where(
            AnalysisReport.input_hash == input_hash,
            AnalysisReport.provider == provider.name,
            AnalysisReport.model == provider.model,
            AnalysisReport.prompt_version == prompt_version,
            AnalysisReport.schema_version == SCHEMA_VERSION,
            AnalysisReport.purpose == AnalysisPurpose.API,
            AnalysisReport.status == AnalysisStatus.SUCCEEDED,
        )
        .order_by(AnalysisReport.created_at.desc(), AnalysisReport.id.desc())
        .limit(1)
    )


def _start_of_utc_day(now: datetime) -> datetime:
    return now.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0)


def runs_today(db: Session, now: datetime | None = None) -> int:
    """AI calls made today (UTC) for officials. Each stored attempt is one call."""
    start = _start_of_utc_day(now or datetime.now(UTC))
    return db.scalar(
        select(func.count())
        .select_from(AnalysisReport)
        .where(AnalysisReport.purpose == AnalysisPurpose.API, AnalysisReport.created_at >= start)
    )


@dataclass(frozen=True)
class DailyUsage:
    limit: int | None  # None: no limit
    used: int
    remaining: int | None
    resets_at: datetime


def daily_usage(db: Session, limit: int | None, now: datetime | None = None) -> DailyUsage:
    now = now or datetime.now(UTC)
    used = runs_today(db, now)
    remaining = None if limit is None else max(0, limit - used)
    return DailyUsage(limit, used, remaining, _start_of_utc_day(now) + timedelta(days=1))


class AnalysisAlreadyRunningError(Exception):
    pass


# Surveys with an analysis in progress. The API is one process, so memory is enough;
# without this, two clicks at once would both call the AI before either is stored.
_running: set[int] = set()
_running_lock = threading.Lock()


@contextmanager
def one_at_a_time(survey_id: int) -> Iterator[None]:
    with _running_lock:
        if survey_id in _running:
            raise AnalysisAlreadyRunningError(survey_id)
        _running.add(survey_id)
    try:
        yield
    finally:
        with _running_lock:
            _running.discard(survey_id)


def check_daily_limit(db: Session, limit: int | None, now: datetime | None = None) -> None:
    if limit is None:
        return
    now = now or datetime.now(UTC)
    if runs_today(db, now) >= limit:
        raise DailyLimitReachedError(limit, _start_of_utc_day(now) + timedelta(days=1))


def prepare_survey_analysis(db: Session, survey: Survey, prompt_version: str = PROMPT_VERSION) -> PreparedAnalysis:
    """The exact model input for the survey's current responses (no model call)."""
    responses = db.scalars(
        select(Response).where(Response.survey_id == survey.id).order_by(Response.id)
    ).all()
    return prepare_analysis(
        SurveyInput(survey.title, survey.description, survey.policy_context),
        [ResponseInput(r.id, r.response_text) for r in responses],
        prompt_version,
    )


def analyze_survey(
    db: Session,
    survey_id: int,
    user: User | None,
    provider: LLMProvider,
    *,
    purpose: AnalysisPurpose = AnalysisPurpose.API,
    daily_limit: int | None = None,
    prompt_version: str = PROMPT_VERSION,
) -> AnalysisOutcome:
    """Analyse a survey's current responses and store every attempt.

    For officials (purpose=API): an identical earlier report is reused instead of
    calling the AI again, and new AI calls are subject to the daily limit.
    Evaluation runs always call the model (repeated runs are the point) and are
    not limited here.
    """
    if user is not None:
        survey = get_visible_survey(db, survey_id, user)  # raises SurveyNotFoundError
    else:
        # Evaluation runs have no requesting user.
        survey = db.get(Survey, survey_id)
        if survey is None:
            raise SurveyNotFoundError(survey_id)
    if survey.status is SurveyStatus.DRAFT:
        raise SurveyNotAnalysableError("Draft surveys have no responses to analyse")

    prepared = prepare_survey_analysis(db, survey, prompt_version)  # raises AnalysisInputError

    if purpose is AnalysisPurpose.API:
        reusable = find_reusable_report(db, prepared.input_hash, provider, prepared.prompt_version)
        if reusable is not None:
            db.commit()
            return AnalysisOutcome(rows=[reusable], reused=True)
        check_daily_limit(db, daily_limit)  # raises DailyLimitReachedError

    # End the read transaction before the (slow) model call, so no database
    # connection or lock is held while waiting on the provider.
    db.commit()

    result = run_prepared(provider, prepared)

    rows = [_to_row(result, attempt, survey_id, user, purpose) for attempt in result.attempts]
    db.add_all(rows)
    db.commit()
    for row in rows:
        db.refresh(row)
    return AnalysisOutcome(rows=rows)


def latest_report(db: Session, survey_id: int) -> AnalysisReport | None:
    """Most recent successful analysis officials should see (evaluation runs excluded)."""
    return db.scalar(
        select(AnalysisReport)
        .where(
            AnalysisReport.survey_id == survey_id,
            AnalysisReport.purpose == AnalysisPurpose.API,
            AnalysisReport.status == AnalysisStatus.SUCCEEDED,
        )
        .order_by(AnalysisReport.created_at.desc(), AnalysisReport.id.desc())
        .limit(1)
    )


def list_runs(db: Session, survey_id: int, *, limit: int, offset: int) -> list[AnalysisReport]:
    return list(
        db.scalars(
            select(AnalysisReport)
            .where(AnalysisReport.survey_id == survey_id, AnalysisReport.purpose == AnalysisPurpose.API)
            .order_by(AnalysisReport.created_at.desc(), AnalysisReport.id.desc())
            .limit(limit)
            .offset(offset)
        )
    )


def sentiment_counts(report: dict) -> dict[str, int]:
    """Counted in code from the per-response labels; never taken from the model."""
    counts = Counter(label["sentiment"] for label in report["response_labels"])
    return {s.value: counts.get(s.value, 0) for s in Sentiment}
