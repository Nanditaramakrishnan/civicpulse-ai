"""Busy-server errors (429/503) are retried automatically and recorded separately,
so the evaluation never counts them as model failures."""

from types import SimpleNamespace

import anthropic
import httpx
import ollama
import pytest
from google.genai import errors as genai_errors

from evaluation.data import schema_validity
from llm.analyzer import run_analysis
from llm.base import LLMProviderError
from llm.providers.anthropic_provider import AnthropicProvider
from llm.providers.fake import FakeProvider
from llm.providers.gemini import GeminiProvider
from llm.providers.ollama_provider import OllamaProvider
from llm.retry import LLMTransientError, RetryPolicy, with_transient_retries
from models import AnalysisReport
from models.enums import AnalysisErrorType, AnalysisPurpose, AnalysisStatus
from tests.test_llm_core import RESPONSES, SURVEY

SCHEMA = {"type": "object", "properties": {}, "additionalProperties": False}
ARGS = dict(system="SYS", user="USER", json_schema=SCHEMA)


class Sleeps(list):
    """Records requested sleeps instead of waiting."""

    def __call__(self, seconds):
        self.append(seconds)


def policy(max_retries=3):
    sleeps = Sleeps()
    return RetryPolicy(max_retries=max_retries, base_delay_seconds=2.0, max_delay_seconds=5.0, sleep=sleeps), sleeps


class Busy(Exception):
    def __init__(self, status):
        super().__init__(f"busy {status}")
        self.status = status


def busy_status(exc):
    return exc.status if isinstance(exc, Busy) else None


def scripted(*results):
    items = list(results)

    def call():
        item = items.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    return call


# --- the retry helper ---------------------------------------------------------


def test_retries_busy_errors_then_succeeds():
    pol, sleeps = policy()
    result, retries = with_transient_retries(scripted(Busy(503), Busy(429), "ok"), busy_status, pol)
    assert result == "ok"
    assert [r.status for r in retries] == [503, 429]
    assert len(sleeps) == 2


def test_backoff_grows_and_is_capped():
    pol, sleeps = policy()
    with pytest.raises(LLMTransientError):
        with_transient_retries(scripted(*[Busy(503)] * 4), busy_status, pol)
    # 2s, 4s, then capped at 5s; each scaled by 75-100% jitter.
    assert 1.5 <= sleeps[0] <= 2.0 and 3.0 <= sleeps[1] <= 4.0 and 3.75 <= sleeps[2] <= 5.0


def test_gives_up_after_max_retries_with_full_log():
    pol, sleeps = policy(max_retries=2)
    with pytest.raises(LLMTransientError) as exc:
        with_transient_retries(scripted(*[Busy(503)] * 3), busy_status, pol)
    assert len(exc.value.retries) == 3  # two retried, plus the final failure
    assert exc.value.retries[-1].delay_ms == 0
    assert len(sleeps) == 2


def test_other_errors_are_not_retried():
    pol, sleeps = policy()
    with pytest.raises(ValueError):
        with_transient_retries(scripted(ValueError("bad request")), busy_status, pol)
    assert sleeps == []


# --- each provider classifies its own busy errors -----------------------------


def gemini_busy_then_ok(status):
    ok = SimpleNamespace(text="{}", candidates=[], usage_metadata=None)
    call = scripted(genai_errors.APIError(status, {"error": {"message": "busy"}}), ok)
    client = SimpleNamespace(models=SimpleNamespace(generate_content=lambda **kw: call()))
    pol, _ = policy()
    return GeminiProvider(api_key="k", model="g", timeout_seconds=1, max_output_tokens=10, retry=pol, client=client)


@pytest.mark.parametrize("status", [429, 503])
def test_gemini_retries_busy_errors(status):
    out = gemini_busy_then_ok(status).generate(**ARGS)
    assert [r.status for r in out.transient_retries] == [status]


def test_gemini_does_not_retry_other_errors():
    call = scripted(genai_errors.APIError(400, {"error": {"message": "bad"}}))
    client = SimpleNamespace(models=SimpleNamespace(generate_content=lambda **kw: call()))
    pol, sleeps = policy()
    provider = GeminiProvider(api_key="k", model="g", timeout_seconds=1, max_output_tokens=10, retry=pol, client=client)
    with pytest.raises(LLMProviderError) as exc:
        provider.generate(**ARGS)
    assert not isinstance(exc.value, LLMTransientError) and sleeps == []


def test_anthropic_retries_overloaded_529_and_disables_sdk_retries():
    request = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
    overloaded = anthropic.InternalServerError(
        "overloaded", response=httpx.Response(529, request=request), body=None
    )
    ok = SimpleNamespace(
        content=[SimpleNamespace(type="text", text="{}")], model="m", stop_reason="end_turn",
        usage=SimpleNamespace(input_tokens=1, output_tokens=1),
    )
    call = scripted(overloaded, ok)
    client = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(create=lambda **kw: call())))
    pol, _ = policy()
    out = AnthropicProvider(api_key="k", model=None, timeout_seconds=1, max_output_tokens=10, retry=pol, client=client).generate(**ARGS)
    assert [r.status for r in out.transient_retries] == [529]

    real = AnthropicProvider(api_key="k", model=None, timeout_seconds=1, max_output_tokens=10)
    assert real._client.max_retries == 0  # every retry goes through our recorder


def test_ollama_retries_queue_full_503():
    ok = SimpleNamespace(message=SimpleNamespace(content="{}"), model="l", done_reason="stop",
                         prompt_eval_count=1, eval_count=1)
    call = scripted(ollama.ResponseError("server busy", 503), ok)
    client = SimpleNamespace(chat=lambda **kw: call())
    pol, _ = policy()
    provider = OllamaProvider(host="h", model="l", timeout_seconds=1, num_ctx=1, max_output_tokens=1, retry=pol, client=client)
    assert [r.status for r in provider.generate(**ARGS).transient_retries] == [503]


# --- analyzer classification --------------------------------------------------


def test_analyzer_records_exhausted_busy_errors_as_transient():
    from llm.retry import TransientRetry

    error = LLMTransientError("provider busy", [TransientRetry(503, "busy", 2000), TransientRetry(503, "busy", 0)])
    result = run_analysis(FakeProvider(outputs=[error, "never used"]), SURVEY, RESPONSES)
    [attempt] = result.attempts  # not retried by the validation loop
    assert attempt.error_type is AnalysisErrorType.TRANSIENT
    assert len(attempt.transient_retries) == 2


def test_successful_attempt_keeps_its_retry_log():
    from llm.base import LLMOutput
    from llm.providers.fake import build_fake_report
    from llm.retry import TransientRetry
    import json

    class BusyOnceProvider(FakeProvider):
        def generate(self, **kwargs):
            report = build_fake_report([(r.id, r.text) for r in RESPONSES])
            return LLMOutput(text=json.dumps(report), model="m",
                             transient_retries=[TransientRetry(503, "busy", 1800)])

    [attempt] = run_analysis(BusyOnceProvider(), SURVEY, RESPONSES).attempts
    assert attempt.succeeded and attempt.error_type is None
    assert attempt.transient_retries[0].status == 503


# --- evaluation: busy errors never count as model failures --------------------


def stored(status, error_type=None, retries=0):
    return AnalysisReport(
        status=status, error_type=error_type, purpose=AnalysisPurpose.EVALUATION,
        transient_retries=[{"status": 503, "message": "busy", "delay_ms": 2000}] * retries,
    )


def test_schema_validity_excludes_busy_and_provider_errors():
    runs = [
        stored(AnalysisStatus.SUCCEEDED, retries=2),  # valid, despite 2 busy retries
        stored(AnalysisStatus.SUCCEEDED),
        stored(AnalysisStatus.SUCCEEDED),
        stored(AnalysisStatus.FAILED, AnalysisErrorType.INVALID_OUTPUT),
        stored(AnalysisStatus.FAILED, AnalysisErrorType.TRANSIENT, retries=4),
        stored(AnalysisStatus.FAILED, AnalysisErrorType.PROVIDER_ERROR),
        stored(AnalysisStatus.FAILED, AnalysisErrorType.REFUSAL),
    ]
    v = schema_validity(runs)
    assert (v.valid, v.invalid, v.refusals) == (3, 1, 1)
    assert (v.excluded_transient, v.excluded_provider_error) == (1, 1)
    assert v.transient_retries == 6
    assert v.rate == 0.75  # 3 valid / (3 valid + 1 invalid); busy runs don't count


def test_schema_validity_rate_is_none_without_judged_runs():
    assert schema_validity([stored(AnalysisStatus.FAILED, AnalysisErrorType.TRANSIENT)]).rate is None


def test_busy_error_message_names_the_provider():
    call = scripted(*[genai_errors.APIError(503, {"error": {"message": "busy"}})] * 4)
    client = SimpleNamespace(models=SimpleNamespace(generate_content=lambda **kw: call()))
    pol, _ = policy()
    provider = GeminiProvider(api_key="k", model="g", timeout_seconds=1, max_output_tokens=10, retry=pol, client=client)
    with pytest.raises(LLMTransientError, match="^gemini: provider busy"):
        provider.generate(**ARGS)
