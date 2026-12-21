"""The report schema is the contract with Claude: test what it accepts and rejects."""

import copy
import json

import pytest
from pydantic import ValidationError

from schemas.report import DecisionReport, Sentiment, Topic

VALID = {
    "summary": "Most respondents support protected bike lanes but worry about lost parking.",
    "overall_sentiment": "mixed",
    "decision_signal": "proceed_with_changes",
    "decision_rationale": "Support is strong, but business parking concerns are concrete.",
    "key_themes": [
        {
            "title": "Cyclist safety",
            "description": "Many describe near-misses on Main St.",
            "topic": "safety",
            "sentiment": "positive",
            "supporting_response_ids": [1, 3],
        }
    ],
    "concerns": [{"concern": "Losing 40 parking spaces hurts shops.", "supporting_response_ids": [2]}],
    "recommendations": [
        {
            "recommendation": "Add short-term loading zones.",
            "rationale": "Keeps delivery and customer access.",
            "supporting_response_ids": [2],
        }
    ],
    "response_labels": [
        {"response_id": 1, "sentiment": "positive", "topics": ["safety"]},
        {"response_id": 2, "sentiment": "negative", "topics": ["local_economy", "transport_and_traffic"]},
        {"response_id": 3, "sentiment": "positive", "topics": ["safety", "environment"]},
    ],
    "confidence": "medium",
    "limitations": ["Only three responses."],
}


def mutated(path: list, value):
    data = copy.deepcopy(VALID)
    target = data
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value
    return data


def test_valid_report_parses():
    report = DecisionReport.model_validate(VALID)
    assert report.response_labels[1].topics == [Topic.LOCAL_ECONOMY, Topic.TRANSPORT_AND_TRAFFIC]
    assert report.overall_sentiment is Sentiment.MIXED


@pytest.mark.parametrize(
    ("path", "value"),
    [
        (["overall_sentiment"], "angry"),  # not in the enum
        (["decision_signal"], "approve"),  # not in the enum
        (["response_labels", 0, "topics"], []),  # at least one topic
        (["response_labels", 0, "topics"], ["safety", "housing", "environment", "other"]),  # at most 3
        (["response_labels", 0, "topics"], ["parking"]),  # not in the topic list
        (["key_themes"], []),  # at least one theme
        (["key_themes", 0, "supporting_response_ids"], []),  # claims must cite responses
        (["summary"], ""),
        (["limitations"], ["x"] * 6),  # at most 5
    ],
)
def test_invalid_reports_rejected(path, value):
    with pytest.raises(ValidationError):
        DecisionReport.model_validate(mutated(path, value))


def test_unexpected_fields_rejected():
    with pytest.raises(ValidationError):
        DecisionReport.model_validate({**VALID, "sentiment_counts": {"positive": 2}})


def test_json_schema_is_structured_output_friendly():
    schema = DecisionReport.model_json_schema()
    text = json.dumps(schema)
    # Structured outputs reject recursive schemas.
    assert "#/$defs/DecisionReport" not in text
    # Every object forbids extra keys.
    for definition in [schema, *schema.get("$defs", {}).values()]:
        if definition.get("type") == "object":
            assert definition.get("additionalProperties") is False


def test_schema_tells_claude_decision_signal_is_advisory():
    description = DecisionReport.model_json_schema()["properties"]["decision_signal"]["description"]
    assert "ADVISORY ONLY" in description


def test_schema_carries_labeling_guide_rules():
    """The rules in docs/LABELING_GUIDE.md must reach Claude through the schema."""
    label = DecisionReport.model_json_schema()["$defs"]["ResponseLabel"]["properties"]
    sentiment, topics = label["sentiment"]["description"], label["topics"]["description"]
    assert "NOT their general mood" in sentiment
    assert "complaint only about the process" in sentiment
    assert "don't infer the writer's motive" in topics
