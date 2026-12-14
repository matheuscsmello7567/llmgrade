"""Loads the answers to grade from JSON Lines: {"id", "question", "answer", "reference"?}."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from llmgrade.models import Case

MAX_ANSWERS = 1000
MAX_ANSWER_CHARS = 20_000
MAX_QUESTION_CHARS = 5_000
MAX_FILE_BYTES = 64 * 1024 * 1024
_ID = re.compile(r"[A-Za-z0-9_.-]{1,64}")
_KEYS = {"id", "question", "answer", "reference"}
_SURROGATE = re.compile(r"[\ud800-\udfff]")


class AnswersError(ValueError):
    """The answers file is missing or malformed."""


def load_answers(path: Path) -> tuple[Case, ...]:
    try:
        if path.stat().st_size > MAX_FILE_BYTES:
            raise AnswersError(f"the answers file is larger than {MAX_FILE_BYTES} bytes")
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        raise AnswersError(f"cannot read the answers {path.name}") from error
    return parse_answers(text)


def parse_answers(text: str) -> tuple[Case, ...]:
    cases: list[Case] = []
    seen: set[str] = set()
    for number, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        case = _case(line, f"line {number}")
        if case.id in seen:
            raise AnswersError(f"line {number}: duplicate id {case.id!r}")
        seen.add(case.id)
        cases.append(case)
        if len(cases) > MAX_ANSWERS:
            raise AnswersError(f"at most {MAX_ANSWERS} answers per run")
    if not cases:
        raise AnswersError("the answers file has no answers")
    return tuple(cases)


def _case(line: str, where: str) -> Case:
    try:
        data: Any = json.loads(line)
    except (json.JSONDecodeError, RecursionError) as error:
        raise AnswersError(f"{where}: not valid JSON") from error
    if not isinstance(data, dict):
        raise AnswersError(f"{where}: must be a JSON object")
    for key in sorted(set(data) - _KEYS):
        raise AnswersError(f"{where}: unknown key {key!r}")
    for key in ("id", "question", "answer"):
        if key not in data:
            raise AnswersError(f"{where}: missing {key!r}")
    case_id = _text(data["id"], f"{where}: id", 64)
    if not _ID.fullmatch(case_id):
        raise AnswersError(f"{where}: id must match [A-Za-z0-9_.-]")
    reference = data.get("reference")
    return Case(
        id=case_id,
        question=_text(data["question"], f"{where}: question", MAX_QUESTION_CHARS),
        answer=_text(data["answer"], f"{where}: answer", MAX_ANSWER_CHARS),
        reference=None
        if "reference" not in data
        else _text(reference, f"{where}: reference", MAX_ANSWER_CHARS),
    )


def _text(value: object, where: str, limit: int) -> str:
    if not isinstance(value, str):
        raise AnswersError(f"{where} must be a string")
    if not 1 <= len(value) <= limit:
        raise AnswersError(f"{where} must be 1 to {limit} characters")
    if _SURROGATE.search(value):
        raise AnswersError(f"{where} must be valid Unicode (no lone surrogates)")
    return value
