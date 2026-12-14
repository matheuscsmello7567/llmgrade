"""Answers from a file of verdicts keyed by "<case id>/<criterion>". Offline and deterministic.

It is what the demo and the tests run on; it never sees a key or the network.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from llmgrade.ports import Completion, CompletionRequest, ProviderError

MAX_VERDICTS = 20_000
MAX_FILE_BYTES = 16 * 1024 * 1024


class VerdictsError(ValueError):
    """The verdicts file is missing or malformed."""


class ScriptedProvider:
    def __init__(self, verdicts: dict[str, Any]) -> None:
        self._verdicts = verdicts

    def complete(self, request: CompletionRequest) -> Completion:
        if request.tag not in self._verdicts:
            raise ProviderError("no_scripted_verdict")
        verdict = self._verdicts[request.tag]
        text = verdict if isinstance(verdict, str) else json.dumps(verdict)
        return Completion(text, 0, 0)


def load_verdicts(path: Path) -> dict[str, Any]:
    try:
        if path.stat().st_size > MAX_FILE_BYTES:
            raise VerdictsError(f"the verdicts file is larger than {MAX_FILE_BYTES} bytes")
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError) as error:
        raise VerdictsError(f"cannot read the verdicts {path.name}") from error
    except (json.JSONDecodeError, RecursionError) as error:
        raise VerdictsError("the verdicts file is not valid JSON") from error
    if not isinstance(data, dict) or len(data) > MAX_VERDICTS:
        raise VerdictsError("the verdicts file must be one JSON object")
    for value in data.values():
        if not isinstance(value, dict | str):
            raise VerdictsError("each verdict must be an object or a string")
    return data
