from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, ForeignKey, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from database import Base

if TYPE_CHECKING:
    from models.survey import Survey
    from models.user import User


class Response(Base):
    __tablename__ = "responses"
    __table_args__ = (
        # One response per citizen per survey. Because survey_id is the leading
        # column, this constraint's index also serves "all responses for survey X"
        # queries, so survey_id needs no separate index.
        UniqueConstraint(
            "survey_id",
            "citizen_id",
            name="uq_responses_survey_id_citizen_id",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)

    survey_id: Mapped[int] = mapped_column(
        ForeignKey("surveys.id", ondelete="CASCADE"),
        nullable=False,
    )

    citizen_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    response_text: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )

    submitted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    survey: Mapped[Survey] = relationship(back_populates="responses")
    citizen: Mapped[User] = relationship(back_populates="responses")

    @property
    def from_visitor(self) -> bool:
        """Written by a demo guest. Says nothing about who; only that it wasn't seeded."""
        return self.citizen.is_guest
