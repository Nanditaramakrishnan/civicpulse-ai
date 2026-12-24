from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, model_validator

from models.enums import SurveyStatus

Title = Annotated[str, Field(min_length=1, max_length=200)]
Description = Annotated[str, Field(min_length=1, max_length=10_000)]
PolicyContext = Annotated[str, Field(max_length=20_000)]


class SurveyCreate(BaseModel):
    """No `status` or `created_by`: new surveys are drafts owned by the caller."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    title: Title
    description: Description
    policy_context: PolicyContext | None = None


class SurveyUpdate(BaseModel):
    """Partial update of a draft's content. Status changes use /status instead."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    title: Title | None = None
    description: Description | None = None
    policy_context: PolicyContext | None = None

    @model_validator(mode="after")
    def at_least_one_field(self) -> "SurveyUpdate":
        if not self.model_fields_set:
            raise ValueError("Provide at least one field to update")
        if "title" in self.model_fields_set and self.title is None:
            raise ValueError("title cannot be null")
        if "description" in self.model_fields_set and self.description is None:
            raise ValueError("description cannot be null")
        return self


class SurveyStatusChange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: SurveyStatus


class SurveyRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    description: str
    policy_context: str | None
    status: SurveyStatus
    created_by: int
    created_at: datetime
    is_demo: bool = Field(description="part of the public demo (owned by the demo account); demo visitors can only answer these")
