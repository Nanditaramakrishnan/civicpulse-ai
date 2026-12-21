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


class LLMProvider(Protocol):
    name: str
    model: str

    def generate(self, *, system: str, user: str, json_schema: dict[str, Any]) -> LLMOutput:
        """Return the model's raw text, constrained to `json_schema` where supported."""
        ...
