from fastapi import APIRouter, HTTPException, Query, status

from deps import CurrentUser, DbSession, GovernmentUser
from models import Survey, User
from models.enums import SurveyStatus
from schemas.survey import SurveyCreate, SurveyRead, SurveyStatusChange, SurveyUpdate
from services import surveys as survey_service

router = APIRouter(prefix="/surveys", tags=["surveys"])


def _visible(db: DbSession, survey_id: int, user: User) -> Survey:
    try:
        return survey_service.get_visible_survey(db, survey_id, user)
    except survey_service.SurveyNotFoundError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Survey not found")


def _owned(db: DbSession, survey_id: int, user: User) -> Survey:
    try:
        return survey_service.get_owned_survey(db, survey_id, user)
    except survey_service.SurveyNotFoundError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Survey not found")
    except survey_service.NotSurveyOwnerError:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="Only the survey's creator can change it")


_NOT_DRAFT = HTTPException(
    status.HTTP_409_CONFLICT, detail="Only draft surveys can be edited or deleted"
)


@router.post("", response_model=SurveyRead, status_code=status.HTTP_201_CREATED)
def create_survey(payload: SurveyCreate, user: GovernmentUser, db: DbSession):
    """Government only. New surveys start as drafts."""
    return survey_service.create_survey(db, user, **payload.model_dump())


@router.get("", response_model=list[SurveyRead])
def list_surveys(
    user: CurrentUser,
    db: DbSession,
    status_filter: SurveyStatus | None = Query(None, alias="status"),
    mine: bool = False,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    """Citizens see open and closed surveys; government users also see drafts."""
    return survey_service.list_surveys(
        db, user, status=status_filter, mine=mine, limit=limit, offset=offset
    )


@router.get("/{survey_id}", response_model=SurveyRead)
def read_survey(survey_id: int, user: CurrentUser, db: DbSession):
    return _visible(db, survey_id, user)


@router.patch("/{survey_id}", response_model=SurveyRead)
def update_survey(survey_id: int, payload: SurveyUpdate, user: GovernmentUser, db: DbSession):
    survey = _owned(db, survey_id, user)
    try:
        return survey_service.update_survey(db, survey, payload.model_dump(exclude_unset=True))
    except survey_service.SurveyNotEditableError:
        raise _NOT_DRAFT


@router.post("/{survey_id}/status", response_model=SurveyRead)
def change_survey_status(
    survey_id: int, payload: SurveyStatusChange, user: GovernmentUser, db: DbSession
):
    """Lifecycle is one-way: draft → open → closed."""
    survey = _owned(db, survey_id, user)
    try:
        return survey_service.change_status(db, survey, payload.status)
    except survey_service.InvalidTransitionError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=str(exc))


@router.delete("/{survey_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_survey(survey_id: int, user: GovernmentUser, db: DbSession):
    survey = _owned(db, survey_id, user)
    try:
        survey_service.delete_survey(db, survey)
    except survey_service.SurveyNotEditableError:
        raise _NOT_DRAFT
