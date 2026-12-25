from datetime import datetime

from pydantic import BaseModel, Field

from models.enums import AnalysisErrorType, AnalysisStatus
from schemas.report import DecisionReport

ADVISORY_NOTICE = (
    "AI-generated analysis to support, not replace, human decisions. "
    "The AI's signal is advisory only. Sentiment counts are computed from the "
    "per-response labels."
)


class AnalysisRead(BaseModel):
    """A successful analysis as shown to officials."""

    id: int
    survey_id: int
    created_at: datetime
    provider: str
    model: str
    prompt_version: str
    schema_version: str
    response_count: int
    sentiment_counts: dict[str, int]
    # True when an identical earlier report was returned instead of calling the AI again.
    reused: bool = False
    advisory_notice: str = ADVISORY_NOTICE
    report: DecisionReport


class AnalysisRunRead(BaseModel):
    """Metadata for one analysis attempt, successful or not."""

    id: int
    created_at: datetime
    status: AnalysisStatus
    error_type: AnalysisErrorType | None
    error: str | None
    provider: str
    model: str
    prompt_version: str
    schema_version: str
    response_count: int
    input_tokens: int | None
    output_tokens: int | None
    latency_ms: int | None
    transient_retry_count: int


class AnalysisQuotaRead(BaseModel):
    """Officials' AI analyses today (UTC). Reused reports don't count."""

    limit: int | None = Field(description="analyses allowed per day; null if unlimited")
    used: int
    remaining: int | None = Field(description="null if unlimited")
    resets_at: datetime
