"""Local models via Ollama, with JSON-schema-constrained output (`format=`)."""

from typing import Any

import httpx
import ollama

from llm.base import LLMOutput, LLMProviderError, LLMTimeoutError
from llm.retry import TRANSIENT_STATUSES, LLMTransientError, RetryPolicy, with_transient_retries


def _transient_status(exc: Exception) -> int | None:
    # Ollama answers 503 when its request queue is full.
    if isinstance(exc, ollama.ResponseError) and exc.status_code in TRANSIENT_STATUSES:
        return exc.status_code
    return None


class OllamaProvider:
    name = "ollama"

    def __init__(
        self,
        *,
        host: str,
        model: str,
        timeout_seconds: float,
        num_ctx: int,
        max_output_tokens: int,
        retry: RetryPolicy | None = None,
        client: Any = None,
    ):
        self.model = model
        self._retry = retry or RetryPolicy()
        self._options = {
            # Default context is too small for hundreds of responses; without this
            # Ollama silently truncates the prompt.
            "num_ctx": num_ctx,
            "num_predict": max_output_tokens,
        }
        self._client = client or ollama.Client(host=host, timeout=timeout_seconds)

    def generate(self, *, system: str, user: str, json_schema: dict[str, Any]) -> LLMOutput:
        messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        try:
            response, retries = with_transient_retries(
                lambda: self._client.chat(
                    model=self.model, messages=messages, format=json_schema, options=self._options
                ),
                _transient_status,
                self._retry,
                label="ollama",
            )
        except LLMTransientError:
            raise
        except ollama.ResponseError as exc:
            raise LLMProviderError(f"ollama: {exc.error}") from exc
        except httpx.TimeoutException as exc:
            raise LLMTimeoutError(f"ollama: request timed out ({exc}); try a larger LLM_TIMEOUT_SECONDS") from exc
        except (httpx.HTTPError, ConnectionError) as exc:
            raise LLMProviderError(f"ollama: cannot reach server ({exc}). Is `ollama serve` running?") from exc

        return LLMOutput(
            text=response.message.content or "",
            model=response.model or self.model,
            stop_reason=response.done_reason,
            input_tokens=response.prompt_eval_count,
            output_tokens=response.eval_count,
            transient_retries=retries,
        )
