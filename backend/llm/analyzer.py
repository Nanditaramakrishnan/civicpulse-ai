"""Run one survey analysis: build the prompt, call the provider, validate, retry once.

Storage is the caller's job; every attempt (successful or not) is returned so it
can be recorded for the evaluation. Each failure is classified (AnalysisErrorType)
so busy-server and configuration problems are never counted as model failures.
"""

import hashlib
import json
import time
from collections.abc import Sequence
from dataclasses import dataclass, field

from llm.base import LLMOutput, LLMProvider, LLMProviderError, LLMTimeoutError
from llm.prompt import PROMPT_VERSION, SYSTEM_PROMPTS, ResponseInput, SurveyInput, build_user_prompt
from llm.retry import LLMTransientError, TransientRetry
from llm.schema import structured_output_schema
from llm.validation import ReportValidationError, validate_report
from models.enums import AnalysisErrorType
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
    error_type: AnalysisErrorType | None = None
    # Busy-server errors retried during this attempt; recorded, never counted as model failures.
    transient_retries: list[TransientRetry] = field(default_factory=list)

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


@dataclass(frozen=True)
class PreparedAnalysis:
    """Everything sent to the model, built without calling it."""

    prompt_version: str
    system_prompt: str
    user_prompt: str
    response_ids: list[int]
    input_hash: str


def prepare_analysis(
    survey: SurveyInput, responses: Sequence[ResponseInput], prompt_version: str = PROMPT_VERSION
) -> PreparedAnalysis:
    """Validate the input and build the prompt and its fingerprint (no model call)."""
    if prompt_version not in SYSTEM_PROMPTS:
        raise ValueError(f"Unknown prompt version {prompt_version!r} (known: {', '.join(SYSTEM_PROMPTS)})")
    system = SYSTEM_PROMPTS[prompt_version]
    if not responses:
        raise AnalysisInputError("There are no responses to analyse")
    if len(responses) > MAX_RESPONSES_PER_ANALYSIS:
        raise AnalysisInputError(
            f"Analysis is limited to {MAX_RESPONSES_PER_ANALYSIS} responses "
            f"(this survey has {len(responses)})"
        )
    ordered = sorted(responses, key=lambda r: r.id)  # stable order -> stable fingerprint
    user = build_user_prompt(survey, ordered)
    return PreparedAnalysis(
        prompt_version=prompt_version,
        system_prompt=system,
        user_prompt=user,
        response_ids=[r.id for r in ordered],
        input_hash=input_fingerprint(system, user, REPORT_JSON_SCHEMA),
    )


def run_analysis(
    provider: LLMProvider,
    survey: SurveyInput,
    responses: Sequence[ResponseInput],
    *,
    max_attempts: int = DEFAULT_MAX_ATTEMPTS,
) -> AnalysisResult:
    return run_prepared(provider, prepare_analysis(survey, responses), max_attempts=max_attempts)


def run_prepared(
    provider: LLMProvider,
    prepared: PreparedAnalysis,
    *,
    max_attempts: int = DEFAULT_MAX_ATTEMPTS,
) -> AnalysisResult:
    user = prepared.user_prompt
    ids = prepared.response_ids
    result = AnalysisResult(
        provider=provider.name,
        prompt_version=prepared.prompt_version,
        schema_version=SCHEMA_VERSION,
        input_hash=prepared.input_hash,
        response_ids=ids,
    )

    for _ in range(max_attempts):
        started = time.perf_counter()
        try:
            output = provider.generate(system=prepared.system_prompt, user=user, json_schema=REPORT_JSON_SCHEMA)
        except LLMTransientError as exc:
            # Busy through every backoff retry (already logged in exc.retries).
            result.attempts.append(
                AnalysisAttempt(
                    model=provider.model,
                    latency_ms=_ms_since(started),
                    error=str(exc),
                    error_type=AnalysisErrorType.TRANSIENT,
                    transient_retries=exc.retries,
                )
            )
            break
        except LLMTimeoutError as exc:
            # Ran out of time: not a model failure, and not retried here (each try is slow).
            result.attempts.append(
                AnalysisAttempt(
                    model=provider.model,
                    latency_ms=_ms_since(started),
                    error=str(exc),
                    error_type=AnalysisErrorType.TRANSIENT,
                )
            )
            break
        except LLMProviderError as exc:
            # Auth, quota, bad request...: repeating would only waste time or money.
            result.attempts.append(
                AnalysisAttempt(
                    model=provider.model,
                    latency_ms=_ms_since(started),
                    error=str(exc),
                    error_type=AnalysisErrorType.PROVIDER_ERROR,
                )
            )
            break

        attempt = AnalysisAttempt(
            model=output.model,
            latency_ms=_ms_since(started),
            output=output,
            transient_retries=list(output.transient_retries),
        )
        result.attempts.append(attempt)
        if output.stop_reason == "refusal":
            attempt.error = "model refused the request"
            attempt.error_type = AnalysisErrorType.REFUSAL
            break
        try:
            attempt.report = validate_report(output.text, ids)
            break
        except ReportValidationError as exc:
            attempt.error = f"invalid report: {exc}"
            attempt.error_type = AnalysisErrorType.INVALID_OUTPUT
            # Fall through to retry: models are non-deterministic, a second try often passes.

    return result


def _ms_since(started: float) -> int:
    return int((time.perf_counter() - started) * 1000)
