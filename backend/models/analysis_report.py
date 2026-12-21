from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from database import Base
from models.enums import AnalysisErrorType, AnalysisPurpose, AnalysisStatus, enum_values

if TYPE_CHECKING:
    from models.survey import Survey


class AnalysisReport(Base):
    """One AI analysis run of a survey, successful or not.

    Every run is stored (including failures) so the evaluation can measure
    schema-validity rates, compare repeated runs, and trace any report back to
    the exact model, prompt, schema and responses that produced it.
    """

    __tablename__ = "analysis_reports"
    __table_args__ = (
        # A successful run always has a validated report; a failed one has an error.
        CheckConstraint(
            "(status = 'succeeded' AND report IS NOT NULL AND error IS NULL) OR "
            "(status = 'failed' AND report IS NULL AND error IS NOT NULL)",
            name="outcome_matches_status",
        ),
        # Every failure says why it failed; successes have no error type.
        CheckConstraint(
            "(status = 'failed') = (error_type IS NOT NULL)",
            name="error_type_matches_status",
        ),
        # "Latest report for survey X" and "all runs for survey X" queries.
        Index("ix_analysis_reports_survey_id_created_at", "survey_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)

    survey_id: Mapped[int] = mapped_column(
        ForeignKey("surveys.id", ondelete="CASCADE"),
        nullable=False,
    )
    # Who asked for it. Nullable: evaluation runs have no requester, and
    # deleting an official's account keeps the reports they requested.
    requested_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    purpose: Mapped[AnalysisPurpose] = mapped_column(
        Enum(
            AnalysisPurpose,
            native_enum=False,
            create_constraint=True,
            length=20,
            name="purpose",
            values_callable=enum_values,
        ),
        nullable=False,
    )
    status: Mapped[AnalysisStatus] = mapped_column(
        Enum(
            AnalysisStatus,
            native_enum=False,
            create_constraint=True,
            length=20,
            name="status",
            values_callable=enum_values,
        ),
        nullable=False,
    )

    # Provenance: exactly what produced this run.
    provider: Mapped[str] = mapped_column(String(30), nullable=False)  # fake | gemini | ollama | anthropic
    model: Mapped[str] = mapped_column(String(100), nullable=False)
    prompt_version: Mapped[str] = mapped_column(String(50), nullable=False)
    schema_version: Mapped[str] = mapped_column(String(50), nullable=False)
    # Snapshot of the responses analysed (they can change while a survey is open).
    response_ids: Mapped[list[int]] = mapped_column(JSONB, nullable=False)
    response_count: Mapped[int] = mapped_column(Integer, nullable=False)
    # SHA-256 of the exact model input. Runs with the same hash saw identical
    # input, so differences between them measure the model's own consistency.
    input_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)

    # Outcome.
    # none_as_null: store Python None as SQL NULL. By default SQLAlchemy writes
    # the JSON value 'null', which IS NOT NULL checks would treat as present.
    report: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True), nullable=True)
    raw_output: Mapped[str | None] = mapped_column(Text, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Why it failed. The evaluation counts only invalid_output as a model failure;
    # transient (busy server) and provider_error (config/network) are excluded.
    error_type: Mapped[AnalysisErrorType | None] = mapped_column(
        Enum(
            AnalysisErrorType,
            native_enum=False,
            create_constraint=True,
            length=20,
            name="error_type",
            values_callable=enum_values,
        ),
        nullable=True,
    )
    # Busy-server errors (HTTP 429/503) retried during this run:
    # [{"status": 503, "message": "...", "delay_ms": 2000}, ...]. Kept separate
    # from `error` so they are never mistaken for model failures.
    transient_retries: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb"), default=list
    )
    stop_reason: Mapped[str | None] = mapped_column(String(50), nullable=True)

    # Cost and speed.
    input_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    output_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    survey: Mapped[Survey] = relationship(back_populates="analysis_reports")
