"""What the HTTP adapters share: status -> fixed error kind, strict JSON decoding.

Error bodies are never read into a message: a provider may echo the request (and the key).
"""

from __future__ import annotations

import json
from typing import Any

from llmgrade.ports import HttpReply, ProviderError


def checked_json(reply: HttpReply) -> dict[str, Any]:
    status = reply.status
    if status in (401, 403):
        raise ProviderError("auth")
    if status == 429:
        raise ProviderError("rate_limited")
    if status >= 500:
        raise ProviderError("server_error")
    if status != 200:
        raise ProviderError(f"http_{status}")
    try:
        data = json.loads(reply.body)
    except (json.JSONDecodeError, UnicodeDecodeError) as error:
        raise ProviderError("bad_response") from error
    if not isinstance(data, dict):
        raise ProviderError("bad_response")
    return data


def tokens(usage: object, key: str) -> int:
    """A token count from an optional usage object; missing counts as 0."""
    if usage is None:
        return 0
    if not isinstance(usage, dict):
        raise ProviderError("bad_response")
    value = usage.get(key, 0)
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ProviderError("bad_response")
    return value
