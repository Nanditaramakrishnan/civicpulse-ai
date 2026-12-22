"""Google Gemini via the google-genai SDK, with JSON-schema-constrained output."""

from typing import Any

import httpx
from google import genai
from google.genai import errors as genai_errors
from google.genai import types

from llm.base import LLMOutput, LLMProviderError, LLMTimeoutError
from llm.retry import TRANSIENT_STATUSES, LLMTransientError, RetryPolicy, with_transient_retries


def _transient_status(exc: Exception) -> int | None:
    if isinstance(exc, genai_errors.APIError) and exc.code in TRANSIENT_STATUSES:
        return exc.code
    return None


class GeminiProvider:
    name = "gemini"

    def __init__(
        self,
        *,
        api_key: str,
        model: str,
        timeout_seconds: float,
        max_output_tokens: int,
        retry: RetryPolicy | None = None,
        client: Any = None,
    ):
        self.model = model
        self._max_output_tokens = max_output_tokens
        self._retry = retry or RetryPolicy()
        # The key is passed explicitly, so nothing depends on system-wide env vars.
        # The SDK does not retry by default; busy errors are retried (and logged) by us.
        self._client = client or genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(timeout=int(timeout_seconds * 1000)),  # milliseconds
        )

    def generate(self, *, system: str, user: str, json_schema: dict[str, Any]) -> LLMOutput:
        config = types.GenerateContentConfig(
            system_instruction=system,
            response_mime_type="application/json",
            response_json_schema=json_schema,
            max_output_tokens=self._max_output_tokens,
        )
        try:
            response, retries = with_transient_retries(
                lambda: self._client.models.generate_content(model=self.model, contents=user, config=config),
                _transient_status,
                self._retry,
                label="gemini",
            )
        except LLMTransientError:
            raise
        except httpx.TimeoutException as exc:
            raise LLMTimeoutError(f"gemini: request timed out ({exc})") from exc
        except genai_errors.APIError as exc:
            if exc.code == 504:  # DEADLINE_EXCEEDED: the server gave up within our timeout
                raise LLMTimeoutError(f"gemini: {exc}") from exc
            raise LLMProviderError(f"gemini: {exc}") from exc

        candidate = response.candidates[0] if response.candidates else None
        finish = candidate.finish_reason if candidate else None
        usage = response.usage_metadata
        return LLMOutput(
            text=response.text or "",
            model=self.model,
            stop_reason=getattr(finish, "name", None) if finish is not None else None,
            input_tokens=usage.prompt_token_count if usage else None,
            output_tokens=usage.candidates_token_count if usage else None,
            transient_retries=retries,
        )
