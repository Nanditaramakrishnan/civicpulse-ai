"""The only way evaluation code reads or starts analysis runs.

Fake-provider runs are keyword placeholders, not model output, so they are
excluded here: they must never count toward schema validity, consistency or
agreement scores. Likewise, busy-server and provider errors are not model
failures: schema_validity() reports them but leaves them out of the rate.
"""

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from llm.base import FAKE_PROVIDER, LLMProvider
from models import AnalysisReport
from models.enums import AnalysisErrorType, AnalysisPurpose, AnalysisStatus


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


@dataclass(frozen=True)
class SchemaValidity:
    """Schema-validity counts for a set of runs.

    Only runs where the model actually answered count toward the rate:
    `valid / (valid + invalid)`. Busy-server (transient) and provider errors
    (auth, quota, network) are reported but excluded, because they say nothing
    about the model. Refusals are reported separately: the model answered, but
    not with a report.
    """

    valid: int
    invalid: int
    refusals: int
    excluded_transient: int
    excluded_provider_error: int
    transient_retries: int  # busy-server retries across all runs, including successful ones

    @property
    def rate(self) -> float | None:
        judged = self.valid + self.invalid
        return self.valid / judged if judged else None


def schema_validity(runs: Iterable[AnalysisReport]) -> SchemaValidity:
    counts = Counter()
    retries = 0
    for run in runs:
        retries += len(run.transient_retries or [])
        if run.status is AnalysisStatus.SUCCEEDED:
            counts["valid"] += 1
        else:
            counts[run.error_type] += 1
    return SchemaValidity(
        valid=counts["valid"],
        invalid=counts[AnalysisErrorType.INVALID_OUTPUT],
        refusals=counts[AnalysisErrorType.REFUSAL],
        excluded_transient=counts[AnalysisErrorType.TRANSIENT],
        excluded_provider_error=counts[AnalysisErrorType.PROVIDER_ERROR],
        transient_retries=retries,
    )
