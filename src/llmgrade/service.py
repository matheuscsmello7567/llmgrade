"""Runs every criterion on every case, in file order, and aggregates the scores.

Numbers stay unrounded here, so the pass check sees 99.999 as less than 100; the
renderers round for display.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from llmgrade.injection import scan
from llmgrade.models import Case, CaseResult, Report, Score, Status
from llmgrade.ports import Criterion, Usage

EXCERPT_CHARS = 200
# Zero-width and bidi controls: an excerpt must read as what it is.
_INVISIBLE = re.compile("[\u200b-\u200f\u202a-\u202e\u2060-\u2069\ufeff]")


def grade(
    rubric: str,
    pass_score: float,
    criteria: Sequence[Criterion],
    cases: Sequence[Case],
    usage: Usage,
) -> Report:
    weights = {criterion.name: criterion.weight for criterion in criteria}
    results = []
    for case in cases:
        scores = tuple(criterion.score(case) for criterion in criteria)
        results.append(
            CaseResult(
                case_id=case.id,
                excerpt=_excerpt(case.answer),
                scores=scores,
                flags=scan(case.answer),
                total=_total(scores, weights),
            )
        )
    totals = [result.total for result in results if result.total is not None]
    return Report(
        rubric=rubric,
        pass_score=pass_score,
        criteria=tuple(weights),
        results=tuple(results),
        overall=sum(totals) / len(totals) if totals else None,
        complete=all(s.status is Status.OK for r in results for s in r.scores),
        calls=usage.calls,
        input_tokens=usage.input_tokens,
        output_tokens=usage.output_tokens,
    )


def _total(scores: Sequence[Score], weights: dict[str, float]) -> float | None:
    graded = [(weights[s.criterion], s.normalized) for s in scores if s.normalized is not None]
    if not graded:
        return None
    weight = sum(w for w, _ in graded)
    return 100 * sum(w * value for w, value in graded) / weight


def _excerpt(answer: str) -> str:
    flat = " ".join(_INVISIBLE.sub("", answer).split())
    return flat if len(flat) <= EXCERPT_CHARS else flat[:EXCERPT_CHARS] + "…"
