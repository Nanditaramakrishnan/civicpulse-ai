from fastapi import APIRouter, HTTPException, Query, status
from fastapi import Response as HTTPResponse

from deps import CitizenUser, DbSession, GovernmentUser, VisitorLimitsDep
from models import User
from schemas.report import Sentiment, Topic
from schemas.response import ResponseCreate, ResponseRead, ResponseUpdate
from services import analytics as analytics_service
from services import responses as response_service
from services import surveys as survey_service
from services import visitors as visitor_service

router = APIRouter(prefix="/surveys/{survey_id}/responses", tags=["responses"])

_NOT_FOUND = HTTPException(status.HTTP_404_NOT_FOUND, detail="Survey not found")
_NOT_OPEN = HTTPException(status.HTTP_409_CONFLICT, detail="This survey is not open for responses")
_NO_RESPONSE = HTTPException(status.HTTP_404_NOT_FOUND, detail="You have not responded to this survey")


def _check_guest(
    db: DbSession, survey_id: int, citizen: User, text: str, limits: visitor_service.VisitorLimits, *, new: bool
) -> None:
    """Demo visitors answer under stricter rules (see services/visitors.py)."""
    if not citizen.is_guest:
        return
    try:
        visitor_service.check_guest_answer(db, survey_id, text, limits, new=new)
    except visitor_service.NotADemoSurveyError:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="Demo visitors can only answer demo surveys")
    except visitor_service.VisitorTextRejectedError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc))
    except visitor_service.VisitorLimitReachedError as exc:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, detail=str(exc))


@router.post("", response_model=ResponseRead, status_code=status.HTTP_201_CREATED)
def submit_response(
    survey_id: int, payload: ResponseCreate, citizen: CitizenUser, db: DbSession, limits: VisitorLimitsDep
):
    """Citizens only, open surveys only, one response per survey. Demo visitors: demo surveys only,
    at most 500 characters, no links or offensive words, and a site-wide daily cap."""
    _check_guest(db, survey_id, citizen, payload.response_text, limits, new=True)
    try:
        return response_service.submit_response(db, survey_id, citizen, payload.response_text)
    except survey_service.SurveyNotFoundError:
        raise _NOT_FOUND
    except response_service.SurveyNotOpenError:
        raise _NOT_OPEN
    except response_service.AlreadyRespondedError:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            detail="You have already responded; edit your existing response instead",
        )


@router.get("", response_model=list[ResponseRead])
def list_responses(
    survey_id: int,
    user: GovernmentUser,
    db: DbSession,
    http_response: HTTPResponse,
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    topic: Topic | None = Query(None, description="only responses the latest AI report labeled with this topic"),
    sentiment: Sentiment | None = Query(None, description="only responses the latest AI report labeled with this sentiment"),
    ids: list[int] | None = Query(
        None, max_length=500, description="only these responses, e.g. the ones an AI report cites for a theme or concern"
    ),
):
    """Government only. Responses are returned without the author's identity.

    With `topic` and/or `sentiment`, only responses matching the latest AI report's
    labels are returned (409 if the survey hasn't been analysed). The headers
    `X-Analysis-Report-Id` and `X-Analysis-Current` say which report was used and
    whether responses changed since; responses added after it are never included.
    With `ids`, only those responses (from this survey) are returned; it combines with the filters above.
    """
    try:
        survey = survey_service.get_visible_survey(db, survey_id, user)
    except survey_service.SurveyNotFoundError:
        raise _NOT_FOUND
    only_ids = None
    if topic is not None or sentiment is not None:
        try:
            match = analytics_service.responses_matching(db, survey, topic=topic, sentiment=sentiment)
        except analytics_service.NotAnalysedError:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                detail="Filtering by topic or sentiment needs an analysis; this survey has not been analysed yet",
            )
        only_ids = match.response_ids
        http_response.headers["X-Analysis-Report-Id"] = str(match.freshness.report_id)
        http_response.headers["X-Analysis-Current"] = str(match.freshness.is_current).lower()
    if ids is not None:
        allowed = None if only_ids is None else set(only_ids)
        only_ids = [i for i in ids if allowed is None or i in allowed]
    return response_service.list_responses(db, survey_id, limit=limit, offset=offset, only_ids=only_ids)


@router.get("/me", response_model=ResponseRead)
def read_my_response(survey_id: int, citizen: CitizenUser, db: DbSession):
    try:
        return response_service.get_own_response(db, survey_id, citizen)
    except response_service.ResponseNotFoundError:
        raise _NO_RESPONSE


@router.put("/me", response_model=ResponseRead)
def update_my_response(
    survey_id: int, payload: ResponseUpdate, citizen: CitizenUser, db: DbSession, limits: VisitorLimitsDep
):
    """Edit your response while the survey is still open (demo visitors: same rules as submitting)."""
    _check_guest(db, survey_id, citizen, payload.response_text, limits, new=False)
    try:
        return response_service.update_own_response(db, survey_id, citizen, payload.response_text)
    except survey_service.SurveyNotFoundError:
        raise _NOT_FOUND
    except response_service.SurveyNotOpenError:
        raise _NOT_OPEN
    except response_service.ResponseNotFoundError:
        raise _NO_RESPONSE


@router.delete("/me", status_code=status.HTTP_204_NO_CONTENT)
def withdraw_my_response(survey_id: int, citizen: CitizenUser, db: DbSession):
    """Withdraw your response while the survey is still open."""
    try:
        response_service.withdraw_own_response(db, survey_id, citizen)
    except survey_service.SurveyNotFoundError:
        raise _NOT_FOUND
    except response_service.SurveyNotOpenError:
        raise _NOT_OPEN
    except response_service.ResponseNotFoundError:
        raise _NO_RESPONSE
