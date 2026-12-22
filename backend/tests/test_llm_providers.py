"""Each real provider maps our request to its SDK and its response back to LLMOutput.

Stand-in clients replace the network, so these run offline and cost nothing.
"""

from types import SimpleNamespace

import anthropic
import httpx
import ollama
import pytest
from google.genai import errors as genai_errors

from config import get_settings
from llm.base import LLMProviderError, LLMTimeoutError
from llm.factory import LLMConfigError, get_provider
from llm.providers.anthropic_provider import DEFAULT_MODEL, FALLBACK_BETA, AnthropicProvider
from llm.providers.fake import FakeProvider
from llm.providers.gemini import GeminiProvider
from llm.providers.ollama_provider import OllamaProvider
from llm.retry import RetryPolicy

NO_WAIT = RetryPolicy(sleep=lambda seconds: None)  # tests never sleep

SCHEMA = {"type": "object", "properties": {}, "additionalProperties": False}
ARGS = dict(system="SYS", user="USER", json_schema=SCHEMA)


class Recorder:
    """Records the call and returns (or raises) a canned result."""

    def __init__(self, result):
        self.result, self.kwargs = result, None

    def __call__(self, **kwargs):
        self.kwargs = kwargs
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


# --- Gemini -------------------------------------------------------------------


def gemini_with(result):
    call = Recorder(result)
    client = SimpleNamespace(models=SimpleNamespace(generate_content=call))
    return GeminiProvider(api_key="k", model="gemini-test", timeout_seconds=10, max_output_tokens=500, retry=NO_WAIT, client=client), call


def test_gemini_request_and_response_mapping():
    response = SimpleNamespace(
        text='{"ok": true}',
        candidates=[SimpleNamespace(finish_reason=SimpleNamespace(name="STOP"))],
        usage_metadata=SimpleNamespace(prompt_token_count=120, candidates_token_count=30),
    )
    provider, call = gemini_with(response)
    out = provider.generate(**ARGS)

    config = call.kwargs["config"]
    assert call.kwargs["model"] == "gemini-test" and call.kwargs["contents"] == "USER"
    assert config.system_instruction == "SYS"
    assert config.response_mime_type == "application/json"
    assert config.response_json_schema == SCHEMA
    assert config.max_output_tokens == 500
    assert (out.text, out.stop_reason, out.input_tokens, out.output_tokens) == ('{"ok": true}', "STOP", 120, 30)


def test_gemini_api_error_becomes_provider_error():
    provider, _ = gemini_with(genai_errors.APIError(400, {"error": {"message": "bad request"}}))
    with pytest.raises(LLMProviderError, match="gemini"):
        provider.generate(**ARGS)


@pytest.mark.parametrize(
    "error",
    [
        genai_errors.APIError(504, {"error": {"message": "Deadline expired", "status": "DEADLINE_EXCEEDED"}}),
        httpx.ReadTimeout("timed out"),
    ],
)
def test_gemini_timeouts_become_timeout_errors(error):
    provider, _ = gemini_with(error)
    with pytest.raises(LLMTimeoutError, match="gemini"):
        provider.generate(**ARGS)


# --- Ollama -------------------------------------------------------------------


def ollama_with(result):
    call = Recorder(result)
    client = SimpleNamespace(chat=call)
    provider = OllamaProvider(
        host="http://x", model="llama-test", timeout_seconds=10, num_ctx=32768, max_output_tokens=500, retry=NO_WAIT, client=client
    )
    return provider, call


def test_ollama_request_and_response_mapping():
    response = SimpleNamespace(
        message=SimpleNamespace(content='{"ok": true}'),
        model="llama-test",
        done_reason="stop",
        prompt_eval_count=100,
        eval_count=40,
    )
    provider, call = ollama_with(response)
    out = provider.generate(**ARGS)

    assert call.kwargs["format"] == SCHEMA
    assert call.kwargs["messages"] == [{"role": "system", "content": "SYS"}, {"role": "user", "content": "USER"}]
    assert call.kwargs["options"] == {"num_ctx": 32768, "num_predict": 500}
    assert (out.text, out.stop_reason, out.input_tokens, out.output_tokens) == ('{"ok": true}', "stop", 100, 40)


@pytest.mark.parametrize(
    ("error", "message"),
    [
        (ollama.ResponseError("model 'x' not found", 404), "not found"),
        (httpx.ConnectError("refused"), "ollama serve"),
    ],
)
def test_ollama_errors_become_provider_errors(error, message):
    provider, _ = ollama_with(error)
    with pytest.raises(LLMProviderError, match=message):
        provider.generate(**ARGS)


def test_ollama_timeout_becomes_timeout_error():
    provider, _ = ollama_with(httpx.ReadTimeout("timed out"))
    with pytest.raises(LLMTimeoutError, match="LLM_TIMEOUT_SECONDS"):
        provider.generate(**ARGS)


# --- Anthropic ----------------------------------------------------------------


def anthropic_with(result, model=None):
    call = Recorder(result)
    client = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(create=call)))
    provider = AnthropicProvider(api_key="k", model=model, timeout_seconds=10, max_output_tokens=500, retry=NO_WAIT, client=client)
    return provider, call


def test_anthropic_request_and_response_mapping():
    response = SimpleNamespace(
        content=[SimpleNamespace(type="fallback"), SimpleNamespace(type="text", text='{"ok": true}')],
        model="claude-opus-5-5",
        stop_reason="end_turn",
        usage=SimpleNamespace(input_tokens=200, output_tokens=50),
    )
    provider, call = anthropic_with(response)
    out = provider.generate(**ARGS)

    kw = call.kwargs
    assert kw["model"] == DEFAULT_MODEL and kw["system"] == "SYS" and kw["max_tokens"] == 500
    assert kw["output_config"]["format"] == {"type": "json_schema", "schema": SCHEMA}
    assert kw["betas"] == [FALLBACK_BETA] and kw["fallbacks"] == "default"
    assert (out.text, out.stop_reason, out.input_tokens, out.output_tokens) == ('{"ok": true}', "end_turn", 200, 50)


def test_anthropic_api_error_becomes_provider_error():
    error = anthropic.APIConnectionError(request=httpx.Request("POST", "https://api.anthropic.com"))
    provider, _ = anthropic_with(error)
    with pytest.raises(LLMProviderError, match="anthropic"):
        provider.generate(**ARGS)


def test_anthropic_timeouts_become_timeout_errors():
    request = httpx.Request("POST", "https://api.anthropic.com")
    for error in (
        anthropic.APITimeoutError(request=request),
        anthropic.APIStatusError("gateway timeout", response=httpx.Response(504, request=request), body=None),
    ):
        provider, _ = anthropic_with(error)
        with pytest.raises(LLMTimeoutError, match="anthropic"):
            provider.generate(**ARGS)


# --- factory ------------------------------------------------------------------


def settings(**overrides):
    return get_settings().model_copy(update=overrides)


def test_factory_defaults_to_fake():
    assert isinstance(get_provider(settings(llm_provider="fake")), FakeProvider)


@pytest.mark.parametrize(
    ("overrides", "missing"),
    [
        ({"llm_provider": "gemini", "llm_model": "m", "gemini_api_key": None}, "GEMINI_API_KEY"),
        ({"llm_provider": "gemini", "llm_model": None, "gemini_api_key": "k"}, "LLM_MODEL"),
        ({"llm_provider": "ollama", "llm_model": None}, "LLM_MODEL"),
        ({"llm_provider": "anthropic", "anthropic_api_key": None}, "ANTHROPIC_API_KEY"),
    ],
)
def test_factory_reports_missing_settings(overrides, missing):
    from pydantic import SecretStr

    if isinstance(overrides.get("gemini_api_key"), str):
        overrides["gemini_api_key"] = SecretStr(overrides["gemini_api_key"])
    with pytest.raises(LLMConfigError, match=missing):
        get_provider(settings(**overrides))


def test_factory_builds_real_providers_without_network():
    from pydantic import SecretStr

    gemini = get_provider(settings(llm_provider="gemini", llm_model="gemini-x", gemini_api_key=SecretStr("k")))
    local = get_provider(settings(llm_provider="ollama", llm_model="llama-x"))
    claude = get_provider(settings(llm_provider="anthropic", llm_model=None, anthropic_api_key=SecretStr("k")))
    assert (gemini.name, gemini.model) == ("gemini", "gemini-x")
    assert (local.name, local.model) == ("ollama", "llama-x")
    assert (claude.name, claude.model) == ("anthropic", DEFAULT_MODEL)


def test_test_suite_always_uses_fake_provider():
    assert get_settings().llm_provider == "fake"
