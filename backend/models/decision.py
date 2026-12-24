from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, CheckConstraint, DateTime, Enum, ForeignKey, Index, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from database import Base
from models.enums import DecisionOutcome, enum_values

if TYPE_CHECKING:
    from models.survey import Survey


class SurveyDecision(Base):
    """An official's final decision on a survey's proposal.

    Every decision is kept; the newest one is the survey's decision. It records
    which AI report the official had in front of them and whether that report
    still matched the responses, which can't be worked out afterwards.
    """

    __tablename__ = "survey_decisions"
    __table_args__ = (
        CheckConstraint("char_length(reason) BETWEEN 1 AND 500", name="reason_length"),
        Index("ix_survey_decisions_survey_id_decided_at", "survey_id", "decided_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    survey_id: Mapped[int] = mapped_column(ForeignKey("surveys.id", ondelete="CASCADE"), nullable=False)
    # The survey's owner. An official who owns surveys can't be deleted, so this stays valid.
    decided_by: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    outcome: Mapped[DecisionOutcome] = mapped_column(
        Enum(
            DecisionOutcome,
            native_enum=False,
            create_constraint=True,
            length=30,
            name="outcome",
            values_callable=enum_values,
        ),
        nullable=False,
    )
    reason: Mapped[str] = mapped_column(String(500), nullable=False)
    # The latest successful AI report when the decision was made (None: not analysed).
    # SET NULL: if that report is ever removed, the decision itself is kept.
    # report_was_current is None only when there was no report to judge.
    analysis_report_id: Mapped[int | None] = mapped_column(
        ForeignKey("analysis_reports.id", ondelete="SET NULL"), nullable=True
    )
    report_was_current: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    decided_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    survey: Mapped[Survey] = relationship(back_populates="decisions")
