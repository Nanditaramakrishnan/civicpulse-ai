from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, Enum, ForeignKey, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from database import Base
from models.enums import SurveyStatus, enum_values

if TYPE_CHECKING:
    from models.analysis_report import AnalysisReport
    from models.decision import SurveyDecision
    from models.response import Response
    from models.user import User


class Survey(Base):
    __tablename__ = "surveys"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    policy_context: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[SurveyStatus] = mapped_column(
        Enum(
            SurveyStatus,
            native_enum=False,
            create_constraint=True,
            length=20,
            name="status",
            values_callable=enum_values,
        ),
        default=SurveyStatus.DRAFT,
        server_default=SurveyStatus.DRAFT.value,
        nullable=False,
    )
    created_by: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    creator: Mapped[User] = relationship(back_populates="surveys")
    responses: Mapped[list[Response]] = relationship(
        back_populates="survey",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    analysis_reports: Mapped[list[AnalysisReport]] = relationship(
        back_populates="survey",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    decisions: Mapped[list[SurveyDecision]] = relationship(
        back_populates="survey",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )

    @property
    def is_demo(self) -> bool:
        """Owned by the public demo account."""
        return self.creator.is_demo
