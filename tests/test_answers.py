"""The answers file is JSON Lines, one graded answer per line, checked strictly."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from llmgrade.answers import MAX_ANSWER_CHARS, AnswersError, load_answers, parse_answers
from llmgrade.models import Case


def _line(**fields: object) -> str:
    return json.dumps(fields)


def test_lines_become_cases_in_file_order() -> None:
    text = "\n".join(
        [
            _line(id="b", question="Q1", answer="A1", reference="R1"),
            "",
            _line(id="a", question="Q2", answer="A2"),
        ]
    )
    assert parse_answers(text) == (Case("b", "Q1", "A1", "R1"), Case("a", "Q2", "A2", None))


def test_load_from_file(tmp_path: Path) -> None:
    path = tmp_path / "a.jsonl"
    path.write_text(_line(id="x", question="q", answer="a") + "\n", encoding="utf-8")
    assert load_answers(path) == (Case("x", "q", "a", None),)


def test_unreadable_file(tmp_path: Path) -> None:
    with pytest.raises(AnswersError, match="cannot read"):
        load_answers(tmp_path / "nope.jsonl")


@pytest.mark.parametrize(
    ("line", "message"),
    [
        ("{", "line 1: not valid JSON"),
        ("[1]", "line 1: must be a JSON object"),
        (_line(id="x", question="q"), "line 1: missing 'answer'"),
        (_line(id="x", question="q", answer="a", extra=1), "line 1: unknown key 'extra'"),
        (_line(id="has space", question="q", answer="a"), "line 1: id must match"),
        (_line(id=7, question="q", answer="a"), "line 1: id must be a string"),
        (_line(id="x", question="", answer="a"), "line 1: question must be 1 to"),
        (_line(id="x", question="q", answer="a" * (MAX_ANSWER_CHARS + 1)), "answer must be 1"),
        (_line(id="x", question="q", answer="a", reference=None), "reference must be a string"),
    ],
)
def test_bad_lines_are_refused(line: str, message: str) -> None:
    with pytest.raises(AnswersError, match=message):
        parse_answers(line)


def test_duplicate_ids_are_refused() -> None:
    line = _line(id="x", question="q", answer="a")
    with pytest.raises(AnswersError, match="line 2: duplicate id 'x'"):
        parse_answers(f"{line}\n{line}")


def test_empty_file_is_refused() -> None:
    with pytest.raises(AnswersError, match="no answers"):
        parse_answers("\n\n")


def test_too_many_answers_are_refused() -> None:
    lines = [_line(id=f"c{i}", question="q", answer="a") for i in range(1001)]
    with pytest.raises(AnswersError, match="at most 1000 answers"):
        parse_answers("\n".join(lines))


def test_lone_surrogates_are_refused() -> None:
    """json.loads accepts them; writing the report later would crash after the calls."""
    with pytest.raises(AnswersError, match="line 1: answer must be valid Unicode"):
        parse_answers(_line(id="x", question="q", answer="a\ud800b"))


def test_deep_nesting_is_a_json_error_not_a_crash() -> None:
    with pytest.raises(AnswersError, match="line 1: not valid JSON"):
        parse_answers("[" * 200_000)


def test_a_file_over_the_size_cap_is_not_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "a.jsonl"
    path.write_text(_line(id="x", question="q", answer="a") + "\n", encoding="utf-8")
    monkeypatch.setattr("llmgrade.answers.MAX_FILE_BYTES", 10)
    with pytest.raises(AnswersError, match="larger than"):
        load_answers(path)
