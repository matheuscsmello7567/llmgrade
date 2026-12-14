"""The two kinds of criterion. Both follow the `Criterion` port."""

from __future__ import annotations

from collections.abc import Callable

from llmgrade.budget import BudgetExceededError
from llmgrade.models import Case, Score, Status
from llmgrade.ports import CompletionRequest, LlmProvider, ProviderError
from llmgrade.prompt import build_prompt
from llmgrade.rubric import KeywordsSpec, LlmSpec
from llmgrade.verdict import VerdictError, parse_verdict


class KeywordsCriterion:
    """Deterministic: the share of the required terms the answer contains (case-insensitive)."""

    def __init__(self, spec: KeywordsSpec) -> None:
        self._spec = spec

    @property
    def name(self) -> str:
        return self._spec.name

    @property
    def weight(self) -> float:
        return self._spec.weight

    def score(self, case: Case) -> Score:
        answer = case.answer.casefold()
        terms = self._spec.terms
        missing = [term for term in terms if term.casefold() not in answer]
        found = len(terms) - len(missing)
        reason = f"missing: {', '.join(missing)}" if missing else "all terms present"
        return Score(self.name, Status.OK, found / len(terms), f"{found}/{len(terms)}", reason)


class LlmCriterion:
    """Asks the judge model for an integer on the criterion's scale."""

    def __init__(
        self, spec: LlmSpec, provider: LlmProvider, nonce_factory: Callable[[], str]
    ) -> None:
        self._spec = spec
        self._provider = provider
        self._nonce = nonce_factory

    @property
    def name(self) -> str:
        return self._spec.name

    @property
    def weight(self) -> float:
        return self._spec.weight

    def score(self, case: Case) -> Score:
        spec = self._spec
        try:
            prompt = build_prompt(spec, case, self._nonce())
        except ValueError:
            return Score(self.name, Status.INVALID, None, "", "the answer holds the prompt fence")
        request = CompletionRequest(prompt.system, prompt.user, f"{case.id}/{spec.name}")
        try:
            completion = self._provider.complete(request)
        except BudgetExceededError:
            return Score(self.name, Status.SKIPPED, None, "", "call budget exhausted")
        except ProviderError as error:
            return Score(self.name, Status.ERROR, None, "", f"judge call failed: {error.kind}")
        try:
            value, reason = parse_verdict(completion.text, spec.scale_min, spec.scale_max)
        except VerdictError as error:
            return Score(self.name, Status.INVALID, None, "", f"invalid verdict: {error}")
        normalized = (value - spec.scale_min) / (spec.scale_max - spec.scale_min)
        return Score(self.name, Status.OK, normalized, f"{value}/{spec.scale_max}", reason)
