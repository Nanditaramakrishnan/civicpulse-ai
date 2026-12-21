"""Survey business rules: visibility, ownership, and the status lifecycle.

Lifecycle (one-way):  draft ──open──▶ open ──close──▶ closed
- Only drafts can be edited or deleted.
- Citizens never see drafts.
- Only the survey's creator can change it.
"""

from sqlalchemy import Select, select, update
from sqlalchemy.orm import Session

from models import Survey, User
from models.enums import SurveyStatus, UserRole

ALLOWED_TRANSITIONS: dict[SurveyStatus, set[SurveyStatus]] = {
    SurveyStatus.DRAFT: {SurveyStatus.OPEN},
    SurveyStatus.OPEN: {SurveyStatus.CLOSED},
    SurveyStatus.CLOSED: set(),
}


class SurveyNotFoundError(Exception):
    pass


class NotSurveyOwnerError(Exception):
    pass


class SurveyNotEditableError(Exception):
    """Raised when editing or deleting a survey that is no longer a draft."""


class InvalidTransitionError(Exception):
    def __init__(self, current: SurveyStatus, target: SurveyStatus):
        super().__init__(f"Cannot change status from {current} to {target}")
        self.current = current
        self.target = target


def _visible_to(query: Select, user: User) -> Select:
    if user.role is UserRole.GOVERNMENT:
        return query
    return query.where(Survey.status != SurveyStatus.DRAFT)


def list_surveys(
    db: Session,
    user: User,
    *,
    status: SurveyStatus | None = None,
    mine: bool = False,
    limit: int = 50,
    offset: int = 0,
) -> list[Survey]:
    query = _visible_to(select(Survey), user)
    if status is not None:
        query = query.where(Survey.status == status)
    if mine:
        query = query.where(Survey.created_by == user.id)
    query = query.order_by(Survey.created_at.desc(), Survey.id.desc()).limit(limit).offset(offset)
    return list(db.scalars(query))


def get_visible_survey(db: Session, survey_id: int, user: User) -> Survey:
    """404 rather than 403 for hidden drafts, so citizens can't probe which ids exist."""
    survey = db.scalar(_visible_to(select(Survey).where(Survey.id == survey_id), user))
    if survey is None:
        raise SurveyNotFoundError(survey_id)
    return survey


def get_owned_survey(db: Session, survey_id: int, user: User) -> Survey:
    survey = get_visible_survey(db, survey_id, user)
    if survey.created_by != user.id:
        raise NotSurveyOwnerError(survey_id)
    return survey


def create_survey(
    db: Session, owner: User, *, title: str, description: str, policy_context: str | None
) -> Survey:
    survey = Survey(
        title=title,
        description=description,
        policy_context=policy_context,
        status=SurveyStatus.DRAFT,
        creator=owner,
    )
    db.add(survey)
    db.commit()
    db.refresh(survey)
    return survey


def update_survey(db: Session, survey: Survey, changes: dict) -> Survey:
    if survey.status is not SurveyStatus.DRAFT:
        # Changing the question after people have answered would make
        # existing responses (and any AI report) refer to a different question.
        raise SurveyNotEditableError(survey.id)
    for field, value in changes.items():
        setattr(survey, field, value)
    db.commit()
    db.refresh(survey)
    return survey


def change_status(db: Session, survey: Survey, target: SurveyStatus) -> Survey:
    current = survey.status
    if target not in ALLOWED_TRANSITIONS[current]:
        raise InvalidTransitionError(current, target)

    # Conditional UPDATE: only succeeds if the status is still what we read.
    # If two requests race (e.g. "close" twice), exactly one wins; the other
    # sees 0 rows updated and gets a conflict instead of a double transition.
    result = db.execute(
        update(Survey)
        .where(Survey.id == survey.id, Survey.status == current)
        .values(status=target)
    )
    if result.rowcount != 1:
        db.rollback()
        db.refresh(survey)
        raise InvalidTransitionError(survey.status, target)
    db.commit()
    db.refresh(survey)
    return survey


def delete_survey(db: Session, survey: Survey) -> None:
    if survey.status is not SurveyStatus.DRAFT:
        # Opened surveys are a public record (and may have responses).
        raise SurveyNotEditableError(survey.id)
    db.delete(survey)
    db.commit()
