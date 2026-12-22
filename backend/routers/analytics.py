"""Analytics for officials (government users only)."""

from fastapi import APIRouter, HTTPException, Query, status

from deps import DbSession, GovernmentUser
from schemas.analytics import OverviewRead, SurveyAnalyticsRead
from services import analytics as analytics_service
from services import surveys as survey_service

router = APIRouter(tags=["analytics"])


@router.get("/surveys/{survey_id}/analytics", response_model=SurveyAnalyticsRead)
def survey_analytics(survey_id: int, user: GovernmentUser, db: DbSession):
    """Participation (exact) plus sentiment and topic numbers from the latest AI report.

    The AI section is null until the survey has been analysed. Check
    `freshness.is_current`: if responses changed after the report, its numbers
    describe the responses as they were.
    """
    try:
        survey = survey_service.get_visible_survey(db, survey_id, user)
    except survey_service.SurveyNotFoundError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Survey not found")
    return analytics_service.survey_analytics(db, survey)


@router.get("/analytics/overview", response_model=OverviewRead)
def overview(
    user: GovernmentUser,
    db: DbSession,
    mine: bool = False,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    """All surveys at a glance. Totals cover every survey (or only yours with `mine=true`);
    the per-survey rows are paginated, newest first."""
    return analytics_service.overview(db, user, mine=mine, limit=limit, offset=offset)
