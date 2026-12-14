"""Caps how many judge calls a run may make and spaces them out.

A decorator around any provider: a run makes at most max_calls calls, each with at most
max_output_tokens of output, whatever the answers file holds. Input per call is bounded by the
answer and question size limits. A failed call counts too (it may have been billed).
"""

from __future__ import annotations

from llmgrade.ports import Clock, Completion, CompletionRequest, LlmProvider


class BudgetExceededError(Exception):
    """No calls left in this run."""


class BudgetedProvider:
    def __init__(
        self, inner: LlmProvider, max_calls: int, min_interval_s: float, clock: Clock
    ) -> None:
        self._inner = inner
        self._max_calls = max_calls
        self._interval = min_interval_s
        self._clock = clock
        self._last: float | None = None
        self.calls = 0
        self.input_tokens = 0
        self.output_tokens = 0

    def complete(self, request: CompletionRequest) -> Completion:
        if self.calls >= self._max_calls:
            raise BudgetExceededError
        if self._last is not None:
            wait = self._last + self._interval - self._clock.monotonic()
            if wait > 0:
                self._clock.sleep(wait)
        self.calls += 1
        self._last = self._clock.monotonic()
        completion = self._inner.complete(request)
        self.input_tokens += completion.input_tokens
        self.output_tokens += completion.output_tokens
        return completion
