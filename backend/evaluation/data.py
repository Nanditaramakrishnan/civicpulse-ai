"""The only way evaluation code reads or starts analysis runs.

Fake-provider runs are keyword placeholders, not model output, so they are
excluded here: they must never count toward schema validity, consistency or
agreement scores.
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from llm.base import FAKE_PROVIDER, LLMProvider
from models import AnalysisReport
from models.enums import AnalysisPurpose


class FakeProviderNotAllowedError(RuntimeError):
    pass


def ensure_real_provider(provider: LLMProvider) -> None:
    """Call before starting evaluation runs; refuses the fake provider."""
    if provider.name == FAKE_PROVIDER:
        raise FakeProviderNotAllowedError(
            "Evaluation needs a real model: set LLM_PROVIDER to gemini, ollama or anthropic"
        )


def evaluation_runs(db: Session, *, survey_id: int | None = None) -> list[AnalysisReport]:
    """Stored evaluation runs from real providers, oldest first."""
    query = (
        select(AnalysisReport)
        .where(
            AnalysisReport.purpose == AnalysisPurpose.EVALUATION,
            AnalysisReport.provider != FAKE_PROVIDER,
        )
        .order_by(AnalysisReport.created_at, AnalysisReport.id)
    )
    if survey_id is not None:
        query = query.where(AnalysisReport.survey_id == survey_id)
    return list(db.scalars(query))
