"""The interfaces the grader depends on. The CLI picks the real adapters; tests use fakes."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol

from llmgrade.models import Case, Report, Score


@dataclass(frozen=True)
class CompletionRequest:
    system: str
    user: str
    tag: str  # "<case id>/<criterion>": for the scripted provider and nothing else


@dataclass(frozen=True)
class Completion:
    text: str
    input_tokens: int
    output_tokens: int


class ProviderError(Exception):
    """A judge call failed. `kind` is a fixed word, safe to print and to publish."""

    def __init__(self, kind: str) -> None:
        super().__init__(kind)
        self.kind = kind


class LlmProvider(Protocol):
    def complete(self, request: CompletionRequest) -> Completion: ...


@dataclass(frozen=True)
class HttpReply:
    status: int
    body: bytes


class Transport(Protocol):
    def post_json(
        self, url: str, headers: dict[str, str], payload: dict[str, Any], timeout: float
    ) -> HttpReply: ...


class Clock(Protocol):
    def monotonic(self) -> float: ...

    def sleep(self, seconds: float) -> None: ...


class Criterion(Protocol):
    @property
    def name(self) -> str: ...

    @property
    def weight(self) -> float: ...

    def score(self, case: Case) -> Score: ...


class Usage(Protocol):
    @property
    def calls(self) -> int: ...

    @property
    def input_tokens(self) -> int: ...

    @property
    def output_tokens(self) -> int: ...


class ReportRenderer(Protocol):
    @property
    def filename(self) -> str: ...

    def render(self, report: Report) -> str: ...


class ResultStore(Protocol):
    def save(self, filename: str, text: str) -> None: ...
