from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Protocol

if TYPE_CHECKING:
    from llm.retry import TransientRetry

# Name of the offline placeholder provider. Its output is never real analysis:
# production refuses to start with it, and evaluation excludes its runs.
FAKE_PROVIDER = "fake"


@dataclass(frozen=True)
class LLMOutput:
    text: str
    model: str  # the model that actually served the request
    stop_reason: str | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    # Busy-server errors retried before this output arrived (not model failures).
    transient_retries: list[TransientRetry] = field(default_factory=list)


class LLMProviderError(Exception):
    """The provider could not produce an output (network, auth, rate limit, refusal...)."""


class LLMTimeoutError(LLMProviderError):
    """The request ran out of time (client timeout or HTTP 504).

    Like a busy server, it says nothing about the model's ability, so it is
    recorded as transient, not as a model failure. It is not retried
    automatically: each try can take minutes.
    """


class LLMProvider(Protocol):
    name: str
    model: str

    def generate(self, *, system: str, user: str, json_schema: dict[str, Any]) -> LLMOutput:
        """Return the model's raw text, constrained to `json_schema` where supported."""
        ...
