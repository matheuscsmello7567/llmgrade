"""Anthropic and OpenAI-compatible adapters, against a fake transport: no network."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from llmgrade.ports import CompletionRequest, HttpReply, ProviderError
from llmgrade.providers.anthropic import AnthropicProvider
from llmgrade.providers.openai_compat import OpenAICompatProvider
from llmgrade.providers.scripted import ScriptedProvider, VerdictsError, load_verdicts
from llmgrade.rubric import JudgeSettings
from tests.fakes import FakeTransport

KEY = "sk-test-0000"
REQUEST = CompletionRequest("SYSTEM", "USER", "c1/correctness")


def _settings(provider: str, url: str) -> JudgeSettings:
    return JudgeSettings(provider, "model-x", url, "K", 3, 123, 7.0, 0.0)


def _reply(status: int, body: object) -> HttpReply:
    return HttpReply(status, json.dumps(body).encode())


ANTHROPIC_OK = {
    "content": [
        {"type": "text", "text": '{"score": 4,'},
        {"type": "text", "text": ' "reason": "x"}'},
    ],
    "usage": {"input_tokens": 50, "output_tokens": 9},
}
OPENAI_OK = {
    "choices": [{"message": {"content": '{"score": 2, "reason": "y"}'}}],
    "usage": {"prompt_tokens": 40, "completion_tokens": 8},
}


def test_anthropic_request_and_reply() -> None:
    transport = FakeTransport([_reply(200, ANTHROPIC_OK)])
    provider = AnthropicProvider(_settings("anthropic", "https://api.test"), KEY, transport)
    completion = provider.complete(REQUEST)
    assert completion.text == '{"score": 4, "reason": "x"}'
    assert (completion.input_tokens, completion.output_tokens) == (50, 9)
    url, headers, payload, timeout = transport.calls[0]
    assert url == "https://api.test/v1/messages"
    assert headers["x-api-key"] == KEY
    assert headers["anthropic-version"] == "2023-06-01"
    assert payload == {
        "model": "model-x",
        "max_tokens": 123,
        "temperature": 0,
        "system": "SYSTEM",
        "messages": [{"role": "user", "content": "USER"}],
    }
    assert timeout == 7.0


def test_openai_request_and_reply() -> None:
    transport = FakeTransport([_reply(200, OPENAI_OK)])
    provider = OpenAICompatProvider(_settings("openai", "http://localhost:1/v1"), KEY, transport)
    completion = provider.complete(REQUEST)
    assert completion.text == '{"score": 2, "reason": "y"}'
    assert (completion.input_tokens, completion.output_tokens) == (40, 8)
    url, headers, payload, _ = transport.calls[0]
    assert url == "http://localhost:1/v1/chat/completions"
    assert headers["Authorization"] == f"Bearer {KEY}"
    assert payload["messages"] == [
        {"role": "system", "content": "SYSTEM"},
        {"role": "user", "content": "USER"},
    ]
    assert (payload["max_tokens"], payload["temperature"], payload["model"]) == (123, 0, "model-x")


def test_openai_without_key_or_usage() -> None:
    body = {"choices": [{"message": {"content": "hi"}}]}
    transport = FakeTransport([_reply(200, body)])
    provider = OpenAICompatProvider(_settings("openai", "http://localhost:1/v1"), None, transport)
    completion = provider.complete(REQUEST)
    assert (completion.text, completion.input_tokens) == ("hi", 0)
    assert "Authorization" not in transport.calls[0][1]


@pytest.mark.parametrize(
    ("status", "kind"),
    [
        (401, "auth"),
        (403, "auth"),
        (429, "rate_limited"),
        (500, "server_error"),
        (529, "server_error"),
        (400, "http_400"),
        (302, "http_302"),
    ],
)
@pytest.mark.parametrize("make", [AnthropicProvider, OpenAICompatProvider])
def test_http_errors_become_fixed_kinds(make: type, status: int, kind: str) -> None:
    secret_body = {"error": {"message": f"bad key {KEY}"}}
    provider = make(
        _settings("x", "https://api.test"), KEY, FakeTransport([_reply(status, secret_body)])
    )
    with pytest.raises(ProviderError) as caught:
        provider.complete(REQUEST)
    assert caught.value.kind == kind
    assert KEY not in str(caught.value)


@pytest.mark.parametrize(
    "body",
    [
        b"not json",
        b"[]",
        json.dumps({"content": "x"}).encode(),
        json.dumps({"content": [{"type": "tool_use"}], "usage": {}}).encode(),
        json.dumps({"content": [{"type": "text", "text": 1}]}).encode(),
        json.dumps(
            {"content": [{"type": "text", "text": "a"}], "usage": {"input_tokens": "1"}}
        ).encode(),
    ],
)
def test_anthropic_bad_bodies(body: bytes) -> None:
    provider = AnthropicProvider(
        _settings("anthropic", "https://a"), KEY, FakeTransport([HttpReply(200, body)])
    )
    with pytest.raises(ProviderError, match="bad_response"):
        provider.complete(REQUEST)


@pytest.mark.parametrize(
    "body",
    [
        b"{",
        json.dumps({"choices": []}).encode(),
        json.dumps({"choices": [{"message": {"content": None}}]}).encode(),
        json.dumps({"choices": [{"message": "x"}]}).encode(),
        json.dumps(
            {"choices": [{"message": {"content": "a"}}], "usage": {"prompt_tokens": -1}}
        ).encode(),
        json.dumps({"choices": [{"message": {"content": "a"}}], "usage": []}).encode(),
    ],
)
def test_openai_bad_bodies(body: bytes) -> None:
    provider = OpenAICompatProvider(
        _settings("openai", "https://a"), KEY, FakeTransport([HttpReply(200, body)])
    )
    with pytest.raises(ProviderError, match="bad_response"):
        provider.complete(REQUEST)


def test_transport_errors_pass_through() -> None:
    provider = AnthropicProvider(
        _settings("anthropic", "https://a"), KEY, FakeTransport([ProviderError("timeout")])
    )
    with pytest.raises(ProviderError, match="timeout"):
        provider.complete(REQUEST)


# Scripted provider: verdicts from a file, for the offline demo.


def test_scripted_returns_the_verdict_for_the_tag() -> None:
    provider = ScriptedProvider({"c1/correctness": {"score": 3, "reason": "meh"}, "c2/x": "raw"})
    assert json.loads(provider.complete(REQUEST).text) == {"score": 3, "reason": "meh"}
    assert provider.complete(CompletionRequest("s", "u", "c2/x")).text == "raw"
    with pytest.raises(ProviderError, match="no_scripted_verdict"):
        provider.complete(CompletionRequest("s", "u", "c9/x"))


def test_load_verdicts(tmp_path: Path) -> None:
    path = tmp_path / "v.json"
    path.write_text('{"a/b": {"score": 1, "reason": "r"}}', encoding="utf-8")
    assert load_verdicts(path) == {"a/b": {"score": 1, "reason": "r"}}


@pytest.mark.parametrize("text", ["{", "[]", '{"a/b": 1}'])
def test_bad_verdict_files(tmp_path: Path, text: str) -> None:
    path = tmp_path / "v.json"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(VerdictsError):
        load_verdicts(path)


def test_missing_verdict_file(tmp_path: Path) -> None:
    with pytest.raises(VerdictsError, match="cannot read"):
        load_verdicts(tmp_path / "none.json")


def test_deeply_nested_verdict_file(tmp_path: Path) -> None:
    path = tmp_path / "v.json"
    path.write_text("[" * 200_000, encoding="utf-8")
    with pytest.raises(VerdictsError, match="not valid JSON"):
        load_verdicts(path)


def test_verdict_file_over_the_size_cap(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "v.json"
    path.write_text("{}", encoding="utf-8")
    monkeypatch.setattr("llmgrade.providers.scripted.MAX_FILE_BYTES", 1)
    with pytest.raises(VerdictsError, match="larger than"):
        load_verdicts(path)
