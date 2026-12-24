from fastapi import APIRouter, HTTPException, status

from deps import DbSession, GovernmentUser, VisitorLimitsDep
from schemas.decision import DecisionCreate, DecisionRead
from services import decisions as decision_service
from services import surveys as survey_service
from services import visitors as visitor_service

router = APIRouter(prefix="/surveys/{survey_id}/decisions", tags=["decisions"])

_NOT_FOUND = HTTPException(status.HTTP_404_NOT_FOUND, detail="Survey not found")


@router.post("", response_model=DecisionRead, status_code=status.HTTP_201_CREATED)
def record_decision(
    survey_id: int, payload: DecisionCreate, user: GovernmentUser, db: DbSession, limits: VisitorLimitsDep
):
    """The survey's owner records the final decision: approve, approve with changes, or reject.

    Every decision is kept; the newest is the survey's decision. It notes the latest
    AI report and whether it was still current, since the AI's signal is only advisory.
    """
    try:
        survey = survey_service.get_owned_survey(db, survey_id, user)
    except survey_service.SurveyNotFoundError:
        raise _NOT_FOUND
    except survey_service.NotSurveyOwnerError:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="Only the survey's creator can decide on it")
    if user.is_demo:
        # Every visitor sees the demo's decisions, so its reasons follow the visitor answer rules.
        try:
            visitor_service.check_visitor_text(payload.reason, limits)
        except visitor_service.VisitorTextRejectedError as exc:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc))
    try:
        return decision_service.record_decision(db, survey, user, payload.outcome, payload.reason)
    except decision_service.SurveyIsDraftError:
        raise HTTPException(status.HTTP_409_CONFLICT, detail="Publish the survey before recording a decision")


@router.get("", response_model=list[DecisionRead])
def list_decisions(survey_id: int, user: GovernmentUser, db: DbSession):
    """Government only. Newest first; the first is the survey's current decision."""
    try:
        survey_service.get_visible_survey(db, survey_id, user)
    except survey_service.SurveyNotFoundError:
        raise _NOT_FOUND
    return decision_service.list_decisions(db, survey_id)
