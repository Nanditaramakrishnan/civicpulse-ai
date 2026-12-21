from fastapi import APIRouter, HTTPException, Query, status

from deps import CitizenUser, DbSession, GovernmentUser
from schemas.response import ResponseCreate, ResponseRead, ResponseUpdate
from services import responses as response_service
from services import surveys as survey_service

router = APIRouter(prefix="/surveys/{survey_id}/responses", tags=["responses"])

_NOT_FOUND = HTTPException(status.HTTP_404_NOT_FOUND, detail="Survey not found")
_NOT_OPEN = HTTPException(status.HTTP_409_CONFLICT, detail="This survey is not open for responses")
_NO_RESPONSE = HTTPException(status.HTTP_404_NOT_FOUND, detail="You have not responded to this survey")


@router.post("", response_model=ResponseRead, status_code=status.HTTP_201_CREATED)
def submit_response(survey_id: int, payload: ResponseCreate, citizen: CitizenUser, db: DbSession):
    """Citizens only, open surveys only, one response per survey."""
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
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
):
    """Government only. Responses are returned without the author's identity."""
    try:
        survey_service.get_visible_survey(db, survey_id, user)
    except survey_service.SurveyNotFoundError:
        raise _NOT_FOUND
    return response_service.list_responses(db, survey_id, limit=limit, offset=offset)


@router.get("/me", response_model=ResponseRead)
def read_my_response(survey_id: int, citizen: CitizenUser, db: DbSession):
    try:
        return response_service.get_own_response(db, survey_id, citizen)
    except response_service.ResponseNotFoundError:
        raise _NO_RESPONSE


@router.put("/me", response_model=ResponseRead)
def update_my_response(survey_id: int, payload: ResponseUpdate, citizen: CitizenUser, db: DbSession):
    """Edit your response while the survey is still open."""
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
