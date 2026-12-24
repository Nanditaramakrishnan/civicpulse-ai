"""Officials' final decisions on surveys.

Only the survey's owner decides, and not while it's a draft. Each decision
records the latest AI report and whether it was still current, so it's clear
later what the official was looking at.
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from models import Survey, SurveyDecision, User
from models.enums import DecisionOutcome, SurveyStatus
from services.analysis import latest_report
from services.analytics import report_freshness


class SurveyIsDraftError(Exception):
    pass


def record_decision(db: Session, survey: Survey, official: User, outcome: DecisionOutcome, reason: str) -> SurveyDecision:
    if survey.status is SurveyStatus.DRAFT:
        raise SurveyIsDraftError(survey.id)
    report = latest_report(db, survey.id)
    decision = SurveyDecision(
        survey_id=survey.id,
        decided_by=official.id,
        outcome=outcome,
        reason=reason,
        analysis_report_id=report.id if report else None,
        report_was_current=report_freshness(db, survey, report).is_current if report else None,
    )
    db.add(decision)
    db.commit()
    db.refresh(decision)
    return decision


def list_decisions(db: Session, survey_id: int) -> list[SurveyDecision]:
    """Newest first: the first one is the survey's current decision."""
    return list(
        db.scalars(
            select(SurveyDecision)
            .where(SurveyDecision.survey_id == survey_id)
            .order_by(SurveyDecision.decided_at.desc(), SurveyDecision.id.desc())
        )
    )
