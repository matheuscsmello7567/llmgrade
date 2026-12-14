"""Loads the rubric: what to grade, how, and which judge to ask.

The file is strict. Unknown keys are errors (a typo must not silently turn a limit off), and
an error names the key but never repeats the value, which could be a URL with a password.
"""

from __future__ import annotations

import ipaddress
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

PROVIDERS = {
    "anthropic": ("https://api.anthropic.com", "ANTHROPIC_API_KEY"),
    "openai": ("https://api.openai.com/v1", "OPENAI_API_KEY"),
}
KINDS = ("llm", "keywords")
MAX_CRITERIA = 20
MAX_TERMS = 20
MAX_SCALE_SPAN = 10
_NAME = re.compile(r"[A-Za-z0-9_.-]{1,64}")
_ENV = re.compile(r"[A-Z_][A-Z0-9_]{0,63}")
_LOOPBACK_NAMES = {"localhost"}
MAX_FILE_BYTES = 1024 * 1024


class RubricError(ValueError):
    """The rubric file is missing, malformed or unsafe."""


@dataclass(frozen=True)
class LlmSpec:
    """A criterion the judge model scores on an integer scale."""

    name: str
    weight: float
    scale_min: int
    scale_max: int
    guidance: str


@dataclass(frozen=True)
class KeywordsSpec:
    """A deterministic criterion: the share of required terms the answer contains."""

    name: str
    weight: float
    terms: tuple[str, ...]


CriterionSpec = LlmSpec | KeywordsSpec


@dataclass(frozen=True)
class JudgeSettings:
    provider: str
    model: str
    base_url: str
    api_key_env: str
    max_calls: int
    max_output_tokens: int
    timeout_s: float
    min_interval_s: float


@dataclass(frozen=True)
class Rubric:
    name: str
    pass_score: float
    criteria: tuple[CriterionSpec, ...]
    judge: JudgeSettings | None

    @property
    def needs_judge(self) -> bool:
        return any(isinstance(spec, LlmSpec) for spec in self.criteria)


class _Table:
    """A TOML table read key by key; leftover keys are reported as unknown."""

    def __init__(self, data: dict[str, Any], where: str) -> None:
        self._data = dict(data)
        self._where = where

    def _key(self, key: str) -> str:
        return f"{self._where}.{key}" if self._where else key

    def take(self, key: str, default: Any = None, *, required: bool = False) -> Any:
        if key not in self._data:
            if required:
                where = self._where or "rubric"
                raise RubricError(f"{where}: missing key {key!r}")
            return default
        return self._data.pop(key)

    def text(self, key: str, limit: int, default: str | None = None) -> str:
        value = self.take(key, default, required=default is None)
        if not isinstance(value, str):
            raise RubricError(f"{self._key(key)}: must be a string")
        if not 1 <= len(value) <= limit:
            raise RubricError(f"{self._key(key)}: must be 1 to {limit} characters")
        return value

    def number(self, key: str, default: float, low: float, high: float) -> float:
        value = self.take(key, default)
        if isinstance(value, bool) or not isinstance(value, int | float):
            raise RubricError(f"{self._key(key)}: must be a number")
        if not low <= value <= high:
            raise RubricError(f"{self._key(key)}: must be between {low:g} and {high:g}")
        return float(value)

    def integer(self, key: str, default: int, low: int, high: int) -> int:
        value = self.take(key, default)
        if isinstance(value, bool) or not isinstance(value, int):
            raise RubricError(f"{self._key(key)}: must be an integer")
        if not low <= value <= high:
            raise RubricError(f"{self._key(key)}: must be between {low} and {high}")
        return value

    def done(self) -> None:
        for key in sorted(self._data):
            raise RubricError(f"{self._where or 'rubric'}: unknown key {key!r}")


def load_rubric(path: Path) -> Rubric:
    try:
        if path.stat().st_size > MAX_FILE_BYTES:
            raise RubricError(f"the rubric is larger than {MAX_FILE_BYTES} bytes")
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        raise RubricError(f"cannot read the rubric {path.name}") from error
    return parse_rubric(text)


def parse_rubric(text: str) -> Rubric:
    try:
        data = tomllib.loads(text)
    except (tomllib.TOMLDecodeError, RecursionError) as error:
        raise RubricError("the rubric is not valid TOML") from error
    root = _Table(data, "")
    name = root.text("name", 100)
    pass_score = root.number("pass_score", 0, 0, 100)
    judge_data = root.take("judge")
    criteria_data = root.take("criteria", [])
    if not isinstance(criteria_data, list) or not 1 <= len(criteria_data) <= MAX_CRITERIA:
        raise RubricError(f"criteria: must be a list of 1 to {MAX_CRITERIA} tables")
    criteria: list[CriterionSpec] = []
    for index, item in enumerate(criteria_data, start=1):
        if not isinstance(item, dict):
            raise RubricError(f"criteria: must be a list of 1 to {MAX_CRITERIA} tables")
        spec = _criterion(_Table(item, f"criteria[{index}]"))
        if any(other.name == spec.name for other in criteria):
            raise RubricError(f"duplicate criterion {spec.name!r}")
        criteria.append(spec)
    judge = None
    if judge_data is not None:
        if not isinstance(judge_data, dict):
            raise RubricError("judge: must be a table")
        judge = _judge(_Table(judge_data, "judge"))
    root.done()
    return Rubric(name, pass_score, tuple(criteria), judge)


def _criterion(table: _Table) -> CriterionSpec:
    name = table.text("name", 64)
    if not _NAME.fullmatch(name):
        raise RubricError(f"{table._key('name')}: must match [A-Za-z0-9_.-]")
    kind = table.text("kind", 20)
    if kind not in KINDS:
        raise RubricError(f"{table._key('kind')}: must be one of {', '.join(KINDS)}")
    weight = table.number("weight", 1, 0.001, 100)
    spec: CriterionSpec
    if kind == "llm":
        low, high = _scale(table)
        spec = LlmSpec(name, weight, low, high, table.text("guidance", 2000))
    else:
        spec = KeywordsSpec(name, weight, _terms(table))
    table.done()
    return spec


def _scale(table: _Table) -> tuple[int, int]:
    value = table.take("scale", [1, 5])
    message = f"{table._key('scale')}: must be [min, max] integers, max - min from 1 to 10"
    if not isinstance(value, list) or len(value) != 2:
        raise RubricError(message)
    low, high = value
    for end in (low, high):
        if isinstance(end, bool) or not isinstance(end, int):
            raise RubricError(message)
    if not 1 <= high - low <= MAX_SCALE_SPAN:
        raise RubricError(message)
    return low, high


def _terms(table: _Table) -> tuple[str, ...]:
    value = table.take("terms", required=True)
    message = f"{table._key('terms')}: must be a list of 1 to {MAX_TERMS} non-empty strings"
    if not isinstance(value, list) or not 1 <= len(value) <= MAX_TERMS:
        raise RubricError(message)
    for term in value:
        if not isinstance(term, str) or not term.strip():
            raise RubricError(message)
    return tuple(value)


def _judge(table: _Table) -> JudgeSettings:
    provider = table.text("provider", 20)
    if provider not in PROVIDERS:
        raise RubricError(f"judge.provider: must be one of {', '.join(PROVIDERS)}")
    default_url, default_env = PROVIDERS[provider]
    model = table.text("model", 100)
    base_url = table.text("base_url", 200, default_url).rstrip("/")
    if not _safe_endpoint(base_url):
        raise RubricError(
            "judge.base_url: must be https (plain http only for localhost), "
            "with no user, password, query or fragment"
        )
    api_key_env = table.text("api_key_env", 64, default_env)
    if not _ENV.fullmatch(api_key_env):
        raise RubricError("judge.api_key_env: must be an environment variable name (A-Z, 0-9, _)")
    settings = JudgeSettings(
        provider=provider,
        model=model,
        base_url=base_url,
        api_key_env=api_key_env,
        max_calls=table.integer("max_calls", 100, 1, 10000),
        max_output_tokens=table.integer("max_output_tokens", 300, 16, 4096),
        timeout_s=table.number("timeout_s", 60, 1, 600),
        min_interval_s=table.number("min_interval_s", 0, 0, 60),
    )
    table.done()
    return settings


def _safe_endpoint(url: str) -> bool:
    parts = urlsplit(url)
    if parts.username or parts.password or parts.query or parts.fragment or not parts.hostname:
        return False
    try:
        parts.port  # noqa: B018 - raises ValueError on "127.0.0.1:80.evil.com" or 99999
    except ValueError:
        return False
    if parts.scheme == "https":
        return True
    return parts.scheme == "http" and _is_loopback(parts.hostname)


def _is_loopback(host: str) -> bool:
    if host in _LOOPBACK_NAMES:
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False
