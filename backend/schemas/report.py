"""The fixed JSON schema Claude must return for a survey decision report.

Design notes:
- Only enums, objects, arrays and strings are used structurally. Structured outputs
  do not support length/count constraints; the Anthropic Python SDK strips them
  from the schema it sends and re-checks them client-side, so the Field limits
  below still apply after parsing.
- Claude labels each response; the sentiment *counts* are computed in our code
  from those labels, never asked of the model (LLMs miscount).
- Every theme, concern and recommendation cites response ids, so our code can
  check that claims are grounded in real responses.
- Field descriptions are sent to Claude as part of the schema. Sentiment and topic
  definitions match docs/LABELING_GUIDE.md, so the model and the human labeler
  apply the same rules.
"""

from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

# Known limitation: one label per response means the report grows with the survey.
# Larger surveys would need batching (future work).
MAX_RESPONSES_PER_ANALYSIS = 300

# Bump when the report schema changes; stored with every analysis run.
SCHEMA_VERSION = "v1"


class Sentiment(StrEnum):
    """Support or opposition toward the survey's proposal, not general mood."""

    POSITIVE = "positive"
    NEGATIVE = "negative"
    NEUTRAL = "neutral"
    MIXED = "mixed"


class Topic(StrEnum):
    """Fixed civic topic list, so labels are comparable across runs and with hand labels."""

    COST_AND_BUDGET = "cost_and_budget"
    SAFETY = "safety"
    ENVIRONMENT = "environment"
    TRANSPORT_AND_TRAFFIC = "transport_and_traffic"
    ACCESSIBILITY_AND_EQUITY = "accessibility_and_equity"
    PUBLIC_HEALTH = "public_health"
    HOUSING = "housing"
    LOCAL_ECONOMY = "local_economy"
    QUALITY_OF_LIFE = "quality_of_life"
    PROCESS_AND_TRUST = "process_and_trust"
    OTHER = "other"


class Confidence(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class DecisionSignal(StrEnum):
    """ADVISORY ONLY: what the feedback, taken as a whole, suggests."""

    PROCEED = "proceed"
    PROCEED_WITH_CHANGES = "proceed_with_changes"
    RECONSIDER = "reconsider"
    INSUFFICIENT_FEEDBACK = "insufficient_feedback"


SENTIMENT_DESCRIPTION = (
    "The respondent's stance toward the proposal, NOT their general mood or tone. "
    "positive = supports it (including support with minor suggestions); "
    "negative = opposes it; "
    "mixed = both real support and real opposition, or support only on a substantial condition; "
    "neutral = no stance (questions, requests for information, off-topic). "
    "A complaint only about the process, with no stated view on the proposal itself, "
    "is neutral (topic process_and_trust); if it also states a view on the proposal, "
    "label that view."
)

TOPICS_DESCRIPTION = (
    "1-3 topics the response is substantially about. Only label topics the response "
    "actually mentions; don't infer the writer's motive. Use 'other' only if none fit."
)

Text = Annotated[str, Field(min_length=1, max_length=1_000)]
ResponseIds = Annotated[
    list[int],
    Field(min_length=1, description="ids of the responses that support this point"),
]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ResponseLabel(_Strict):
    response_id: int
    sentiment: Sentiment = Field(description=SENTIMENT_DESCRIPTION)
    topics: Annotated[
        list[Topic],
        Field(
            min_length=1,
            max_length=3,
            description=TOPICS_DESCRIPTION,
        ),
    ]


class Theme(_Strict):
    title: Annotated[str, Field(min_length=1, max_length=120)]
    description: Text
    topic: Topic
    sentiment: Sentiment = Field(description=SENTIMENT_DESCRIPTION)
    supporting_response_ids: ResponseIds


class Concern(_Strict):
    concern: Text
    supporting_response_ids: ResponseIds


class Recommendation(_Strict):
    recommendation: Text
    rationale: Text
    supporting_response_ids: ResponseIds


class DecisionReport(_Strict):
    summary: Annotated[str, Field(min_length=1, max_length=2_000)]
    overall_sentiment: Sentiment = Field(description=SENTIMENT_DESCRIPTION)
    decision_signal: DecisionSignal = Field(
        description=(
            "ADVISORY ONLY, never a decision: what the feedback as a whole suggests. "
            "Use insufficient_feedback when there are too few or too unclear responses."
        )
    )
    decision_rationale: Text
    key_themes: Annotated[list[Theme], Field(min_length=1, max_length=8)]
    concerns: Annotated[list[Concern], Field(max_length=10)]
    recommendations: Annotated[list[Recommendation], Field(max_length=8)]
    response_labels: Annotated[
        list[ResponseLabel],
        Field(description="exactly one label for every response provided, by response_id"),
    ]
    confidence: Confidence
    limitations: Annotated[list[Text], Field(max_length=5)]
