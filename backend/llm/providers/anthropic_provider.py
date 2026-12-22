"""Anthropic Claude with structured outputs (`output_config.format`).

Uses messages.create (not .parse) so the raw text and token usage are kept even
when the output fails our validation; validation is shared with other providers.
Server-side refusal fallbacks are enabled: if the model declines, the API re-runs
the request on a fallback model within the same call.
"""

from typing import Any

import anthropic

from llm.base import LLMOutput, LLMProviderError, LLMTimeoutError
from llm.retry import TRANSIENT_STATUSES, LLMTransientError, RetryPolicy, with_transient_retries

DEFAULT_MODEL = "claude-opus-5-5"
FALLBACK_BETA = "server-side-fallback-2026-07-01"
# Anthropic signals "overloaded" with 529, its equivalent of 503.
ANTHROPIC_TRANSIENT_STATUSES = TRANSIENT_STATUSES | {529}


def _transient_status(exc: Exception) -> int | None:
    if isinstance(exc, anthropic.APIStatusError) and exc.status_code in ANTHROPIC_TRANSIENT_STATUSES:
        return exc.status_code
    return None


class AnthropicProvider:
    name = "anthropic"

    def __init__(
        self,
        *,
        api_key: str,
        model: str | None,
        timeout_seconds: float,
        max_output_tokens: int,
        retry: RetryPolicy | None = None,
        client: Any = None,
    ):
        self.model = model or DEFAULT_MODEL
        self._max_tokens = max_output_tokens
        self._retry = retry or RetryPolicy()
        # api_key passed explicitly: the SDK would otherwise look at env vars/profiles.
        # max_retries=0: the SDK would otherwise retry 429/5xx silently; we retry
        # busy errors ourselves so every retry is recorded.
        self._client = client or anthropic.Anthropic(api_key=api_key, timeout=timeout_seconds, max_retries=0)

    def generate(self, *, system: str, user: str, json_schema: dict[str, Any]) -> LLMOutput:
        try:
            response, retries = with_transient_retries(
                lambda: self._client.beta.messages.create(
                    model=self.model,
                    max_tokens=self._max_tokens,
                    system=system,
                    messages=[{"role": "user", "content": user}],
                    output_config={
                        "format": {"type": "json_schema", "schema": json_schema},
                        "effort": "high",  # Opus 5.5 defaults to medium; analysis quality matters here
                    },
                    betas=[FALLBACK_BETA],
                    fallbacks="default",
                ),
                _transient_status,
                self._retry,
                label="anthropic",
            )
        except LLMTransientError:
            raise
        except anthropic.APITimeoutError as exc:
            raise LLMTimeoutError(f"anthropic: request timed out ({exc})") from exc
        except anthropic.APIStatusError as exc:
            if exc.status_code == 504:
                raise LLMTimeoutError(f"anthropic: {exc}") from exc
            raise LLMProviderError(f"anthropic: {exc}") from exc
        except anthropic.APIError as exc:
            raise LLMProviderError(f"anthropic: {exc}") from exc

        text = "".join(block.text for block in response.content if block.type == "text")
        return LLMOutput(
            text=text,
            model=response.model,
            stop_reason=response.stop_reason,  # "refusal" if the whole fallback chain declined
            input_tokens=response.usage.input_tokens,
            output_tokens=response.usage.output_tokens,
            transient_retries=retries,
        )
