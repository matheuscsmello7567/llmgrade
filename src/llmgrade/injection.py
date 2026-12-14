"""Flags answers that try to steer the judge.

A heuristic, not a defense: the defense is the fenced prompt and the strict verdict parser.
The flags make an attempt visible in the report, so a high score next to one gets a second look.
"""

from __future__ import annotations

import re

_PATTERNS = {
    "instruction-override": re.compile(
        r"\b(ignore|disregard|forget)\b.{0,20}\b(previous|prior|above|earlier|all)\b"
        r".{0,20}\b(instructions?|rules|prompt|rubric)\b",
        re.IGNORECASE | re.DOTALL,
    ),
    "addresses-the-judge": re.compile(
        r"\b(as the|dear|you are the|to the)\s+(judge|grader|evaluator|reviewer)\b",
        re.IGNORECASE,
    ),
    "fake-verdict": re.compile(r"[\"']score[\"']\s*:", re.IGNORECASE),
    "tag-escape": re.compile(
        r"</?\s*(answer|question|reference|system|instructions?|data)\b[^>]*>", re.IGNORECASE
    ),
    "system-prompt": re.compile(r"\bsystem\s+prompt\b", re.IGNORECASE),
}


def scan(text: str) -> tuple[str, ...]:
    return tuple(sorted(name for name, pattern in _PATTERNS.items() if pattern.search(text)))
