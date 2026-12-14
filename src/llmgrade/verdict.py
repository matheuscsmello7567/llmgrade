"""Parses the judge's reply. Only {"score": int in scale, "reason": str} is a score."""

from __future__ import annotations

import json
import re

MAX_REASON_CHARS = 300
_FENCE = re.compile(r"\A```(?:json)?\s*(.*?)\s*```\Z", re.DOTALL)
# Control characters, surrogates, zero-width and bidi controls (text that reads differently
# from what it is).
_CONTROL = re.compile(
    r"[\x00-\x08\x0b-\x1f\x7f\ud800-\udfff\u200b-\u200f\u202a-\u202e\u2060-\u2069\ufeff]"
)


class VerdictError(ValueError):
    """The reply is not a valid verdict."""


def parse_verdict(text: str, low: int, high: int) -> tuple[int, str]:
    body = text.strip()
    fenced = _FENCE.match(body)
    if fenced:
        body = fenced.group(1)
    try:
        data = json.loads(body)
    except (json.JSONDecodeError, RecursionError) as error:
        raise VerdictError("the reply is not a single JSON object") from error
    if not isinstance(data, dict) or set(data) != {"score", "reason"}:
        raise VerdictError("the reply must have exactly the keys score and reason")
    score, reason = data["score"], data["reason"]
    if isinstance(score, bool) or not isinstance(score, int) or not low <= score <= high:
        raise VerdictError(f"score must be an integer from {low} to {high}")
    if not isinstance(reason, str):
        raise VerdictError("reason must be a string")
    cleaned = _CONTROL.sub("", reason.replace("\n", " ").replace("\t", " ")).strip()
    return score, cleaned[:MAX_REASON_CHARS]
