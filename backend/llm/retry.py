"""Automatic retry for temporary "server busy" errors (HTTP 429 and 503).

These say nothing about the model's ability, so each retry is recorded
separately (TransientRetry) and the evaluation never counts them as model
failures. Retries use exponential backoff with jitter: 2s, 4s, 8s (capped),
each scaled by a random 75-100% so many clients don't retry in lockstep.
"""

import random
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TypeVar

from llm.base import LLMProviderError

T = TypeVar("T")

TRANSIENT_STATUSES = frozenset({429, 503})


@dataclass(frozen=True)
class TransientRetry:
    status: int
    message: str
    delay_ms: int  # how long we waited before trying again (0 for the final failure)


@dataclass(frozen=True)
class RetryPolicy:
    max_retries: int = 3
    base_delay_seconds: float = 2.0
    max_delay_seconds: float = 30.0
    sleep: Callable[[float], None] = field(default=time.sleep, compare=False)


class LLMTransientError(LLMProviderError):
    """The provider stayed busy through every retry."""

    def __init__(self, message: str, retries: list[TransientRetry]):
        super().__init__(message)
        self.retries = retries


def with_transient_retries(
    call: Callable[[], T],
    transient_status: Callable[[Exception], int | None],
    policy: RetryPolicy,
    label: str = "llm",
) -> tuple[T, list[TransientRetry]]:
    """Run `call`, retrying when `transient_status(exc)` returns a status code.

    Returns the result plus the log of transient errors that were retried.
    Any other exception propagates unchanged for the provider to wrap.
    """
    retries: list[TransientRetry] = []
    for attempt in range(policy.max_retries + 1):
        try:
            return call(), retries
        except Exception as exc:
            status = transient_status(exc)
            if status is None:
                raise
            message = str(exc)[:1500]  # long enough to keep the provider's quota details
            if attempt == policy.max_retries:
                retries.append(TransientRetry(status=status, message=message, delay_ms=0))
                raise LLMTransientError(
                    f"{label}: provider busy (HTTP {status}) after {policy.max_retries} retries: {message}",
                    retries,
                ) from exc
            delay = min(policy.max_delay_seconds, policy.base_delay_seconds * 2**attempt)
            delay *= random.uniform(0.75, 1.0)
            retries.append(TransientRetry(status=status, message=message, delay_ms=int(delay * 1000)))
            policy.sleep(delay)
    raise AssertionError("unreachable")
