"""OpenAI-compatible chat completions adapter: OpenAI, Ollama, LM Studio, vLLM and others."""

from __future__ import annotations

from llmgrade.ports import Completion, CompletionRequest, ProviderError, Transport
from llmgrade.providers.common import checked_json, tokens
from llmgrade.rubric import JudgeSettings


class OpenAICompatProvider:
    def __init__(self, settings: JudgeSettings, api_key: str | None, transport: Transport) -> None:
        self._settings = settings
        self._key = api_key
        self._transport = transport

    def complete(self, request: CompletionRequest) -> Completion:
        settings = self._settings
        headers = {} if self._key is None else {"Authorization": f"Bearer {self._key}"}
        reply = self._transport.post_json(
            f"{settings.base_url}/chat/completions",
            headers,
            {
                "model": settings.model,
                "max_tokens": settings.max_output_tokens,
                "temperature": 0,
                "messages": [
                    {"role": "system", "content": request.system},
                    {"role": "user", "content": request.user},
                ],
            },
            settings.timeout_s,
        )
        data = checked_json(reply)
        choices = data.get("choices")
        if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
            raise ProviderError("bad_response")
        message = choices[0].get("message")
        text = message.get("content") if isinstance(message, dict) else None
        if not isinstance(text, str):
            raise ProviderError("bad_response")
        usage = data.get("usage")
        return Completion(text, tokens(usage, "prompt_tokens"), tokens(usage, "completion_tokens"))
