from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, Query, Response, status

from deps import AnalysisDailyLimit, DbSession, GovernmentUser, LLMProviderDep
from llm.analyzer import AnalysisInputError
from models import AnalysisReport
from models.enums import AnalysisErrorType
from schemas.analysis import AnalysisQuotaRead, AnalysisRead, AnalysisRunRead
from services import analysis as analysis_service
from services import surveys as survey_service

router = APIRouter(prefix="/surveys/{survey_id}/analysis", tags=["analysis"])

_NOT_FOUND = HTTPException(status.HTTP_404_NOT_FOUND, detail="Survey not found")


def _to_read(row: AnalysisReport, *, reused: bool = False) -> AnalysisRead:
    return AnalysisRead(
        id=row.id,
        survey_id=row.survey_id,
        created_at=row.created_at,
        provider=row.provider,
        model=row.model,
        prompt_version=row.prompt_version,
        schema_version=row.schema_version,
        response_count=row.response_count,
        sentiment_counts=analysis_service.sentiment_counts(row.report),
        reused=reused,
        report=row.report,
    )


def _failure(rows: list[AnalysisReport]) -> HTTPException:
    last = rows[-1]
    run_ids = [r.id for r in rows]
    if last.error_type is AnalysisErrorType.TRANSIENT:
        return HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"message": "The AI provider is busy or too slow to respond. Please try again shortly.", "run_ids": run_ids},
            headers={"Retry-After": "60"},
        )
    if last.error_type is AnalysisErrorType.PROVIDER_ERROR:
        return HTTPException(
            status.HTTP_502_BAD_GATEWAY,
            detail={"message": "The AI provider returned an error.", "run_ids": run_ids},
        )
    return HTTPException(
        status.HTTP_502_BAD_GATEWAY,
        detail={"message": "The AI model did not produce a valid report.", "run_ids": run_ids},
    )


@router.post(
    "",
    response_model=AnalysisRead,
    status_code=status.HTTP_201_CREATED,
    responses={200: {"description": "An identical earlier report was reused (no AI call)"}},
)
def run_analysis(
    survey_id: int,
    user: GovernmentUser,
    db: DbSession,
    provider: LLMProviderDep,
    daily_limit: AnalysisDailyLimit,
    response: Response,
):
    """Government only. Analyses the survey's current responses (open or closed survey).

    If the responses, prompt, schema, provider and model are identical to an earlier
    successful analysis, that report is returned (200, `reused: true`) without
    calling the AI. Otherwise the AI is called (201), subject to the daily limit.
    Every attempt is stored, including failures.
    """
    if user.is_demo:
        # The public demo account may only analyse its own (demo) surveys.
        try:
            survey_service.get_owned_survey(db, survey_id, user)
        except survey_service.SurveyNotFoundError:
            raise _NOT_FOUND
        except survey_service.NotSurveyOwnerError:
            raise HTTPException(status.HTTP_403_FORBIDDEN, detail="The demo account can only analyse demo surveys")
    try:
        with analysis_service.one_at_a_time(survey_id):
            outcome = analysis_service.analyze_survey(db, survey_id, user, provider, daily_limit=daily_limit)
    except analysis_service.AnalysisAlreadyRunningError:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            detail="This survey is already being analysed. It takes a minute or two; refresh to see the new report.",
        )
    except survey_service.SurveyNotFoundError:
        raise _NOT_FOUND
    except analysis_service.SurveyNotAnalysableError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=str(exc))
    except AnalysisInputError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc))
    except analysis_service.DailyLimitReachedError as exc:
        wait = max(1, int((exc.resets_at - datetime.now(UTC)).total_seconds()))
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            detail={"message": str(exc), "limit": exc.limit, "resets_at": exc.resets_at.isoformat()},
            headers={"Retry-After": str(wait)},
        )

    if outcome.reused:
        response.status_code = status.HTTP_200_OK
        return _to_read(outcome.rows[0], reused=True)

    succeeded = next((r for r in reversed(outcome.rows) if r.report is not None), None)
    if succeeded is None:
        raise _failure(outcome.rows)
    return _to_read(succeeded)


@router.get("", response_model=AnalysisRead)
def latest_analysis(survey_id: int, user: GovernmentUser, db: DbSession):
    """Government only. The most recent successful analysis."""
    try:
        survey_service.get_visible_survey(db, survey_id, user)
    except survey_service.SurveyNotFoundError:
        raise _NOT_FOUND
    row = analysis_service.latest_report(db, survey_id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="This survey has not been analysed yet")
    return _to_read(row)


@router.get("/runs", response_model=list[AnalysisRunRead])
def analysis_runs(
    survey_id: int,
    user: GovernmentUser,
    db: DbSession,
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    """Government only. Every analysis attempt, newest first, including failures."""
    try:
        survey_service.get_visible_survey(db, survey_id, user)
    except survey_service.SurveyNotFoundError:
        raise _NOT_FOUND
    rows = analysis_service.list_runs(db, survey_id, limit=limit, offset=offset)
    return [
        AnalysisRunRead(
            **{f: getattr(row, f) for f in AnalysisRunRead.model_fields if f != "transient_retry_count"},
            transient_retry_count=len(row.transient_retries),
        )
        for row in rows
    ]


quota_router = APIRouter(prefix="/analysis", tags=["analysis"])


@quota_router.get("/quota", response_model=AnalysisQuotaRead)
def analysis_quota(user: GovernmentUser, db: DbSession, daily_limit: AnalysisDailyLimit):
    """Government only. AI analyses used today and left before the daily limit resets (00:00 UTC)."""
    usage = analysis_service.daily_usage(db, daily_limit)
    return AnalysisQuotaRead(limit=usage.limit, used=usage.used, remaining=usage.remaining, resets_at=usage.resets_at)
