"""Plain data: what is graded and what came out. No behaviour, no I/O."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


@dataclass(frozen=True)
class Case:
    """One answer to grade. `answer` comes from the model under test: untrusted text."""

    id: str
    question: str
    answer: str
    reference: str | None


class Status(StrEnum):
    OK = "ok"
    INVALID = "invalid"  # the judge answered, but not with a valid verdict
    ERROR = "error"  # the provider failed (timeout, HTTP error, ...)
    SKIPPED = "skipped"  # the call budget ran out


@dataclass(frozen=True)
class Score:
    """One criterion applied to one case. `normalized` is in [0, 1], or None when not OK."""

    criterion: str
    status: Status
    normalized: float | None
    raw: str
    reason: str


@dataclass(frozen=True)
class CaseResult:
    case_id: str
    excerpt: str  # start of the answer, shown in the report (escaped there)
    scores: tuple[Score, ...]
    flags: tuple[str, ...]
    total: float | None  # weighted 0-100 over the OK scores; None when none is OK


@dataclass(frozen=True)
class Report:
    rubric: str
    pass_score: float
    criteria: tuple[str, ...]
    results: tuple[CaseResult, ...]
    overall: float | None
    complete: bool  # every score OK
    calls: int
    input_tokens: int
    output_tokens: int

    @property
    def passed(self) -> bool:
        return self.complete and self.overall is not None and self.overall >= self.pass_score
