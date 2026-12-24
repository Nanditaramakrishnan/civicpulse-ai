from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

from models.enums import DecisionOutcome

Reason = Annotated[str, Field(min_length=1, max_length=500)]


class DecisionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    outcome: DecisionOutcome
    reason: Reason


class DecisionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    survey_id: int
    outcome: DecisionOutcome
    reason: str
    decided_at: datetime
    analysis_report_id: int | None = Field(description="the AI report the official had when deciding; null if none")
    report_was_current: bool | None = Field(
        description="whether that report still matched the responses when the decision was made; null if no report"
    )
