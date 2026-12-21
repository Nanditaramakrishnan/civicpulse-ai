"""Run one survey analysis: build the prompt, call the provider, validate, retry once.

Storage is the caller's job; every attempt (successful or not) is returned so it
can be recorded for the evaluation's schema-validity rate.
"""

import hashlib
import json
import time
from collections.abc import Sequence
from dataclasses import dataclass, field

from llm.base import LLMOutput, LLMProvider, LLMProviderError
from llm.prompt import PROMPT_VERSION, SYSTEM_PROMPT, ResponseInput, SurveyInput, build_user_prompt
from llm.schema import structured_output_schema
from llm.validation import ReportValidationError, validate_report
from schemas.report import MAX_RESPONSES_PER_ANALYSIS, SCHEMA_VERSION, DecisionReport

DEFAULT_MAX_ATTEMPTS = 2  # first try + one retry when the output fails validation
REPORT_JSON_SCHEMA = structured_output_schema(DecisionReport)


class AnalysisInputError(ValueError):
    pass


@dataclass
class AnalysisAttempt:
    model: str
    latency_ms: int
    output: LLMOutput | None = None
    report: DecisionReport | None = None
    error: str | None = None

    @property
    def succeeded(self) -> bool:
        return self.report is not None


@dataclass
class AnalysisResult:
    provider: str
    prompt_version: str
    schema_version: str
    input_hash: str
    response_ids: list[int]
    attempts: list[AnalysisAttempt] = field(default_factory=list)

    @property
    def report(self) -> DecisionReport | None:
        return next((a.report for a in reversed(self.attempts) if a.succeeded), None)


def input_fingerprint(system: str, user: str, schema: dict) -> str:
    """SHA-256 of the exact model input; equal hashes mean identical input."""
    payload = json.dumps({"system": system, "user": user, "schema": schema}, sort_keys=True)
    return hashlib.sha256(payload.encode()).hexdigest()


def run_analysis(
    provider: LLMProvider,
    survey: SurveyInput,
    responses: Sequence[ResponseInput],
    *,
    max_attempts: int = DEFAULT_MAX_ATTEMPTS,
) -> AnalysisResult:
    if not responses:
        raise AnalysisInputError("There are no responses to analyse")
    if len(responses) > MAX_RESPONSES_PER_ANALYSIS:
        raise AnalysisInputError(
            f"Analysis is limited to {MAX_RESPONSES_PER_ANALYSIS} responses "
            f"(this survey has {len(responses)})"
        )

    ordered = sorted(responses, key=lambda r: r.id)  # stable order -> stable fingerprint
    user = build_user_prompt(survey, ordered)
    ids = [r.id for r in ordered]
    result = AnalysisResult(
        provider=provider.name,
        prompt_version=PROMPT_VERSION,
        schema_version=SCHEMA_VERSION,
        input_hash=input_fingerprint(SYSTEM_PROMPT, user, REPORT_JSON_SCHEMA),
        response_ids=ids,
    )

    for _ in range(max_attempts):
        started = time.perf_counter()
        try:
            output = provider.generate(system=SYSTEM_PROMPT, user=user, json_schema=REPORT_JSON_SCHEMA)
        except LLMProviderError as exc:
            # Not retried here: SDKs already retry transient errors, and repeating
            # auth or quota failures only wastes time (or money).
            result.attempts.append(
                AnalysisAttempt(model=provider.model, latency_ms=_ms_since(started), error=str(exc))
            )
            break

        attempt = AnalysisAttempt(model=output.model, latency_ms=_ms_since(started), output=output)
        result.attempts.append(attempt)
        if output.stop_reason == "refusal":
            attempt.error = "model refused the request"
            break
        try:
            attempt.report = validate_report(output.text, ids)
            break
        except ReportValidationError as exc:
            attempt.error = f"invalid report: {exc}"
            # Fall through to retry: models are non-deterministic, a second try often passes.

    return result


def _ms_since(started: float) -> int:
    return int((time.perf_counter() - started) * 1000)
