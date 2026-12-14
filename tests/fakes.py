"""Test doubles for the ports. No network anywhere."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from llmgrade.ports import Completion, CompletionRequest, HttpReply, ProviderError


@dataclass
class FakeTransport:
    """Records each POST and answers with the queued replies (or raises queued errors)."""

    replies: list[HttpReply | ProviderError]
    calls: list[tuple[str, dict[str, str], dict[str, Any], float]] = field(default_factory=list)

    def post_json(
        self, url: str, headers: dict[str, str], payload: dict[str, Any], timeout: float
    ) -> HttpReply:
        self.calls.append((url, headers, payload, timeout))
        reply = self.replies.pop(0)
        if isinstance(reply, ProviderError):
            raise reply
        return reply


@dataclass
class FakeProvider:
    """Answers every request with the same text, or by tag; records the requests."""

    text: str = '{"score": 5, "reason": "ok"}'
    by_tag: dict[str, str | ProviderError] = field(default_factory=dict)
    requests: list[CompletionRequest] = field(default_factory=list)

    def complete(self, request: CompletionRequest) -> Completion:
        self.requests.append(request)
        answer = self.by_tag.get(request.tag, self.text)
        if isinstance(answer, ProviderError):
            raise answer
        return Completion(answer, 10, 3)


@dataclass
class FakeClock:
    now: float = 100.0
    slept: list[float] = field(default_factory=list)

    def monotonic(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += seconds
