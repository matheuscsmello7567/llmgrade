"""Anthropic Messages API adapter (https://docs.anthropic.com/en/api/messages)."""

from __future__ import annotations

from llmgrade.ports import Completion, CompletionRequest, ProviderError, Transport
from llmgrade.providers.common import checked_json, tokens
from llmgrade.rubric import JudgeSettings

API_VERSION = "2023-06-01"


class AnthropicProvider:
    def __init__(self, settings: JudgeSettings, api_key: str, transport: Transport) -> None:
        self._settings = settings
        self._key = api_key
        self._transport = transport

    def complete(self, request: CompletionRequest) -> Completion:
        settings = self._settings
        reply = self._transport.post_json(
            f"{settings.base_url}/v1/messages",
            {"x-api-key": self._key, "anthropic-version": API_VERSION},
            {
                "model": settings.model,
                "max_tokens": settings.max_output_tokens,
                "temperature": 0,
                "system": request.system,
                "messages": [{"role": "user", "content": request.user}],
            },
            settings.timeout_s,
        )
        data = checked_json(reply)
        blocks = data.get("content")
        if not isinstance(blocks, list):
            raise ProviderError("bad_response")
        texts = [b["text"] for b in blocks if isinstance(b, dict) and "text" in b]
        strings = [text for text in texts if isinstance(text, str)]
        if not strings or len(strings) != len(texts):
            raise ProviderError("bad_response")
        usage = data.get("usage")
        return Completion(
            "".join(strings), tokens(usage, "input_tokens"), tokens(usage, "output_tokens")
        )
