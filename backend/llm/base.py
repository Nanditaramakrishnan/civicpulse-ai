from dataclasses import dataclass
from typing import Any, Protocol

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


class LLMProviderError(Exception):
    """The provider could not produce an output (network, auth, rate limit, refusal...)."""


class LLMProvider(Protocol):
    name: str
    model: str

    def generate(self, *, system: str, user: str, json_schema: dict[str, Any]) -> LLMOutput:
        """Return the model's raw text, constrained to `json_schema` where supported."""
        ...
