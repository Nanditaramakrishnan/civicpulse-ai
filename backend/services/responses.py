"""Response business rules.

- Citizens can submit, edit or withdraw their response only while the survey is open.
- One response per citizen per survey (enforced by a unique constraint).
- Government users can read responses but never see who wrote them.
"""

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from models import Response, Survey, User
from models.enums import SurveyStatus, UserRole
from services.surveys import SurveyNotFoundError


class SurveyNotOpenError(Exception):
    pass


class AlreadyRespondedError(Exception):
    pass


class ResponseNotFoundError(Exception):
    pass


def _lock_open_survey(db: Session, survey_id: int, user: User) -> Survey:
    """Load the survey with a shared row lock and check it is open.

    FOR SHARE lets many citizens submit at once, but makes a concurrent
    "close survey" UPDATE wait until this transaction commits. So a response
    can never slip in after the survey was closed.
    """
    survey = db.scalar(select(Survey).where(Survey.id == survey_id).with_for_update(read=True))
    if survey is None or (survey.status is SurveyStatus.DRAFT and user.role is not UserRole.GOVERNMENT):
        db.rollback()  # release the lock
        raise SurveyNotFoundError(survey_id)
    if survey.status is not SurveyStatus.OPEN:
        db.rollback()  # release the lock
        raise SurveyNotOpenError(survey_id)
    return survey


def _own_response(db: Session, survey_id: int, citizen: User) -> Response | None:
    return db.scalar(
        select(Response).where(Response.survey_id == survey_id, Response.citizen_id == citizen.id)
    )


def submit_response(db: Session, survey_id: int, citizen: User, text: str) -> Response:
    _lock_open_survey(db, survey_id, citizen)
    response = Response(survey_id=survey_id, citizen_id=citizen.id, response_text=text)
    db.add(response)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if "uq_responses_survey_id_citizen_id" in str(exc.orig):
            raise AlreadyRespondedError(survey_id) from exc
        raise
    db.refresh(response)
    return response


def get_own_response(db: Session, survey_id: int, citizen: User) -> Response:
    response = _own_response(db, survey_id, citizen)
    if response is None:
        raise ResponseNotFoundError(survey_id)
    return response


def update_own_response(db: Session, survey_id: int, citizen: User, text: str) -> Response:
    _lock_open_survey(db, survey_id, citizen)
    response = _own_response(db, survey_id, citizen)
    if response is None:
        db.rollback()
        raise ResponseNotFoundError(survey_id)
    response.response_text = text
    db.commit()
    db.refresh(response)
    return response


def withdraw_own_response(db: Session, survey_id: int, citizen: User) -> None:
    _lock_open_survey(db, survey_id, citizen)
    response = _own_response(db, survey_id, citizen)
    if response is None:
        db.rollback()
        raise ResponseNotFoundError(survey_id)
    db.delete(response)
    db.commit()


def list_responses(
    db: Session, survey_id: int, *, limit: int, offset: int, only_ids: list[int] | None = None
) -> list[Response]:
    # The author is loaded only for the from_visitor flag; it never leaves the API.
    query = select(Response).options(joinedload(Response.citizen)).where(Response.survey_id == survey_id)
    if only_ids is not None:
        query = query.where(Response.id.in_(only_ids))
    query = query.order_by(Response.submitted_at, Response.id).limit(limit).offset(offset)
    return list(db.scalars(query))
