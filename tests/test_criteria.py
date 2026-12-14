"""Criteria turn one case into one score, and never let a failure look like a grade."""

from __future__ import annotations

from llmgrade.budget import BudgetedProvider
from llmgrade.criteria import KeywordsCriterion, LlmCriterion
from llmgrade.models import Case, Score, Status
from llmgrade.ports import ProviderError
from llmgrade.rubric import KeywordsSpec, LlmSpec
from tests.fakes import FakeClock, FakeProvider

CASE = Case("c1", "Refund window?", "Within 30 days, bring the RECEIPT.", "30 days")
NONCE = "ab" * 16
SPEC = LlmSpec("correctness", 2.0, 1, 5, "Right?")


def test_keywords_share_of_terms_found_case_insensitive() -> None:
    criterion = KeywordsCriterion(
        KeywordsSpec("policy", 1.0, ("30 days", "receipt", "store credit"))
    )
    assert (criterion.name, criterion.weight) == ("policy", 1.0)
    assert criterion.score(CASE) == Score(
        "policy", Status.OK, 2 / 3, "2/3", "missing: store credit"
    )


def test_keywords_all_found() -> None:
    criterion = KeywordsCriterion(KeywordsSpec("policy", 1.0, ("receipt",)))
    assert criterion.score(CASE) == Score("policy", Status.OK, 1.0, "1/1", "all terms present")


def test_llm_score_is_normalized_over_the_scale() -> None:
    provider = FakeProvider(text='{"score": 4, "reason": "Close."}')
    criterion = LlmCriterion(SPEC, provider, lambda: NONCE)
    assert (criterion.name, criterion.weight) == ("correctness", 2.0)
    assert criterion.score(CASE) == Score("correctness", Status.OK, 0.75, "4/5", "Close.")
    request = provider.requests[0]
    assert request.tag == "c1/correctness"
    assert f"<answer-{NONCE}>" in request.user


def test_llm_invalid_verdict_is_not_a_score() -> None:
    criterion = LlmCriterion(SPEC, FakeProvider(text="Score: 5"), lambda: NONCE)
    score = criterion.score(CASE)
    assert (score.status, score.normalized, score.raw) == (Status.INVALID, None, "")
    assert "JSON" in score.reason


def test_llm_provider_error_is_recorded_by_kind() -> None:
    provider = FakeProvider(by_tag={"c1/correctness": ProviderError("rate_limited")})
    score = LlmCriterion(SPEC, provider, lambda: NONCE).score(CASE)
    assert score == Score("correctness", Status.ERROR, None, "", "judge call failed: rate_limited")


def test_llm_budget_exhausted_is_skipped() -> None:
    budget = BudgetedProvider(FakeProvider(), 0, 0.0, FakeClock())
    score = LlmCriterion(SPEC, budget, lambda: NONCE).score(CASE)
    assert score == Score("correctness", Status.SKIPPED, None, "", "call budget exhausted")


def test_answer_holding_the_nonce_is_invalid_not_sent() -> None:
    provider = FakeProvider()
    case = Case("c1", "q", f"x {NONCE}", None)
    score = LlmCriterion(SPEC, provider, lambda: NONCE).score(case)
    assert score.status is Status.INVALID
    assert provider.requests == []
