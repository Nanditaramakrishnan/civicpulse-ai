"""Anthropic Claude with structured outputs (`output_config.format`).

Uses messages.create (not .parse) so the raw text and token usage are kept even
when the output fails our validation; validation is shared with other providers.
Server-side refusal fallbacks are enabled: if the model declines, the API re-runs
the request on a fallback model within the same call.
"""

from typing import Any

import anthropic

from llm.base import LLMOutput, LLMProviderError

DEFAULT_MODEL = "claude-opus-5-5"
FALLBACK_BETA = "server-side-fallback-2026-07-01"


class AnthropicProvider:
    name = "anthropic"

    def __init__(self, *, api_key: str, model: str | None, timeout_seconds: float, max_output_tokens: int, client: Any = None):
        self.model = model or DEFAULT_MODEL
        self._max_tokens = max_output_tokens
        # api_key passed explicitly: the SDK would otherwise look at env vars/profiles.
        self._client = client or anthropic.Anthropic(api_key=api_key, timeout=timeout_seconds)

    def generate(self, *, system: str, user: str, json_schema: dict[str, Any]) -> LLMOutput:
        try:
            response = self._client.beta.messages.create(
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
            )
        except anthropic.APIError as exc:
            raise LLMProviderError(f"anthropic: {exc}") from exc

        text = "".join(block.text for block in response.content if block.type == "text")
        return LLMOutput(
            text=text,
            model=response.model,
            stop_reason=response.stop_reason,  # "refusal" if the whole fallback chain declined
            input_tokens=response.usage.input_tokens,
            output_tokens=response.usage.output_tokens,
        )
