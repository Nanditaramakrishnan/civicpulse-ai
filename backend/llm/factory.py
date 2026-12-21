"""Build the provider selected by the LLM_PROVIDER setting."""

from config import Settings, get_settings
from llm.base import LLMProvider
from llm.retry import RetryPolicy


class LLMConfigError(Exception):
    pass


def _require(value, setting: str, provider: str):
    if not value:
        raise LLMConfigError(f"LLM_PROVIDER={provider} requires {setting} in backend/.env")
    return value


def get_provider(settings: Settings | None = None) -> LLMProvider:
    s = settings or get_settings()
    provider = s.llm_provider
    retry = RetryPolicy(
        max_retries=s.llm_transient_max_retries,
        base_delay_seconds=s.llm_transient_base_delay_seconds,
    )

    # Provider SDKs are imported lazily, so the fake provider needs none of them.
    if provider == "fake":
        from llm.providers.fake import FakeProvider

        return FakeProvider(model=s.llm_model or "fake-keyword-v1")

    if provider == "gemini":
        from llm.providers.gemini import GeminiProvider

        key = _require(s.gemini_api_key, "GEMINI_API_KEY", provider)
        return GeminiProvider(
            api_key=key.get_secret_value(),
            model=_require(s.llm_model, "LLM_MODEL", provider),
            timeout_seconds=s.llm_timeout_seconds,
            max_output_tokens=s.llm_max_output_tokens,
            retry=retry,
        )

    if provider == "ollama":
        from llm.providers.ollama_provider import OllamaProvider

        return OllamaProvider(
            host=s.ollama_host,
            model=_require(s.llm_model, "LLM_MODEL", provider),
            timeout_seconds=s.llm_timeout_seconds,
            num_ctx=s.ollama_num_ctx,
            max_output_tokens=s.llm_max_output_tokens,
            retry=retry,
        )

    if provider == "anthropic":
        from llm.providers.anthropic_provider import AnthropicProvider

        key = _require(s.anthropic_api_key, "ANTHROPIC_API_KEY", provider)
        return AnthropicProvider(
            api_key=key.get_secret_value(),
            model=s.llm_model,
            timeout_seconds=s.llm_timeout_seconds,
            max_output_tokens=s.llm_max_output_tokens,
            retry=retry,
        )

    raise LLMConfigError(f"Unknown LLM_PROVIDER: {provider}")
