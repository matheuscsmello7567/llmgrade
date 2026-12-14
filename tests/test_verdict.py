"""The judge's reply is parsed strictly: anything but the expected JSON is not a score."""

from __future__ import annotations

import json

import pytest

from llmgrade.verdict import MAX_REASON_CHARS, VerdictError, parse_verdict


def test_plain_json() -> None:
    assert parse_verdict('{"score": 4, "reason": "Mostly right."}', 1, 5) == (4, "Mostly right.")


def test_code_fence_and_whitespace_are_tolerated() -> None:
    text = '\n```json\n{"score": 1, "reason": "Wrong."}\n```\n'
    assert parse_verdict(text, 1, 5) == (1, "Wrong.")


def test_reason_is_cleaned_and_capped() -> None:
    reason = "a\x00b\nc" + "x" * 1000
    _, cleaned = parse_verdict(json.dumps({"score": 2, "reason": reason}), 1, 5)
    assert cleaned.startswith("ab c")
    assert len(cleaned) == MAX_REASON_CHARS


@pytest.mark.parametrize(
    "text",
    [
        "Score: 5",
        "[5]",
        '{"score": 6, "reason": "x"}',
        '{"score": 0, "reason": "x"}',
        '{"score": 4.5, "reason": "x"}',
        '{"score": true, "reason": "x"}',
        '{"score": "5", "reason": "x"}',
        '{"score": 4}',
        '{"score": 4, "reason": 3}',
        '{"score": 4, "reason": "x", "bonus": 1}',
        'Sure! {"score": 5, "reason": "x"}',
        '{"score": 4, "reason": "x"} {"score": 5, "reason": "y"}',
        "",
    ],
)
def test_anything_else_is_invalid(text: str) -> None:
    with pytest.raises(VerdictError):
        parse_verdict(text, 1, 5)


def test_surrogates_are_dropped_from_the_reason() -> None:
    assert parse_verdict('{"score": 3, "reason": "a\\ud800b"}', 1, 5) == (3, "ab")


def test_deep_nesting_is_invalid_not_a_crash() -> None:
    with pytest.raises(VerdictError):
        parse_verdict("[" * 200_000, 1, 5)


def test_bidi_controls_are_dropped_from_the_reason() -> None:
    assert parse_verdict('{"score": 3, "reason": "a\\u202eb\\u200dc"}', 1, 5) == (3, "abc")
