from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

ResponseText = Annotated[str, Field(min_length=1, max_length=5_000)]


class ResponseCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    response_text: ResponseText


class ResponseUpdate(ResponseCreate):
    pass


class ResponseRead(BaseModel):
    """Deliberately has no citizen_id: government users see what was said, not who said it."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    survey_id: int
    response_text: str
    submitted_at: datetime
    from_visitor: bool = Field(description="written by a demo visitor rather than part of the sample data")
