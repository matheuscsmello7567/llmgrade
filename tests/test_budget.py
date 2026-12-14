"""The budget stops calls past the limit and spaces them out."""

from __future__ import annotations

import pytest

from llmgrade.budget import BudgetedProvider, BudgetExceededError
from llmgrade.ports import CompletionRequest, ProviderError
from tests.fakes import FakeClock, FakeProvider

REQUEST = CompletionRequest("s", "u", "c1/x")


def _budget(max_calls: int, interval: float = 0.0) -> tuple[BudgetedProvider, FakeClock]:
    clock = FakeClock()
    return BudgetedProvider(FakeProvider(), max_calls, interval, clock), clock


def test_counts_calls_and_tokens_and_stops_at_the_limit() -> None:
    budget, _ = _budget(2)
    budget.complete(REQUEST)
    budget.complete(REQUEST)
    with pytest.raises(BudgetExceededError):
        budget.complete(REQUEST)
    assert (budget.calls, budget.input_tokens, budget.output_tokens) == (2, 20, 6)


def test_spaces_calls_by_the_minimum_interval() -> None:
    budget, clock = _budget(5, interval=2.0)
    budget.complete(REQUEST)
    clock.now += 0.5
    budget.complete(REQUEST)
    clock.now += 3.0
    budget.complete(REQUEST)
    assert clock.slept == [1.5]


def test_a_failed_call_still_counts() -> None:
    inner = FakeProvider(by_tag={"c1/x": ProviderError("timeout")})
    budget = BudgetedProvider(inner, 1, 0.0, FakeClock())
    with pytest.raises(ProviderError):
        budget.complete(REQUEST)
    with pytest.raises(BudgetExceededError):
        budget.complete(REQUEST)
    assert budget.calls == 1
