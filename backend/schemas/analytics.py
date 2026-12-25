from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field

from models.enums import DecisionOutcome, SurveyStatus
from schemas.analysis import ADVISORY_NOTICE


class _Read(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class DailyCountRead(_Read):
    date: date
    responses: int


class ParticipationRead(_Read):
    """Exact numbers from the database."""

    responses: int
    first_response_at: datetime | None
    last_response_at: datetime | None
    per_day: list[DailyCountRead] = Field(description="every UTC day from first to last response, zeros included")


class ReportFreshnessRead(_Read):
    report_id: int
    analysed_at: datetime
    provider: str
    model: str
    prompt_version: str
    analysed_responses: int
    current_responses: int
    new_since: int
    removed_since: int
    is_current: bool = Field(
        description="false if any response was added, edited or withdrawn after the report; "
        "the AI numbers then describe the responses as they were"
    )


class SentimentShareRead(_Read):
    count: int
    percent: float


class TopicStatsRead(_Read):
    topic: str
    responses: int
    percent: float
    sentiment: dict[str, int]


class AILabelStatsRead(_Read):
    """Counted in code from the latest report's per-response labels."""

    labeled_responses: int
    sentiment: dict[str, SentimentShareRead]
    topics: list[TopicStatsRead]
    overall_sentiment: str
    decision_signal: str = Field(description="ADVISORY ONLY")
    confidence: str
    advisory_notice: str = ADVISORY_NOTICE


class SurveyAnalyticsRead(_Read):
    survey_id: int
    title: str
    status: SurveyStatus
    participation: ParticipationRead
    freshness: ReportFreshnessRead | None = Field(description="null until the survey has been analysed")
    ai: AILabelStatsRead | None = Field(description="null until the survey has been analysed")


class SurveySummaryRead(_Read):
    survey_id: int
    title: str
    status: SurveyStatus
    created_by_me: bool
    responses: int
    last_response_at: datetime | None
    analysed_at: datetime | None
    overall_sentiment: str | None
    decision_signal: str | None = Field(description="ADVISORY ONLY")
    analysis_is_current: bool | None
    decision: DecisionOutcome | None = Field(description="the latest official decision; null while pending")
    decided_at: datetime | None


class OverviewRead(_Read):
    surveys_by_status: dict[str, int]
    total_responses: int
    responses_last_7_days: int
    responses_last_30_days: int
    surveys: list[SurveySummaryRead]
    advisory_notice: str = ADVISORY_NOTICE
