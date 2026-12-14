"""Writes the report files into one directory. Follows the `ResultStore` port."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path


class DirectoryStore:
    def __init__(self, directory: Path) -> None:
        self._directory = directory

    def save(self, filename: str, text: str) -> None:
        if not filename or filename in {".", ".."} or Path(filename).name != filename:
            raise ValueError("the report name must be a plain file name")
        self._directory.mkdir(parents=True, exist_ok=True)
        target = self._directory / filename
        handle, temporary = tempfile.mkstemp(dir=self._directory, prefix=".tmp-")
        try:
            with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as file:
                file.write(text)
            os.replace(temporary, target)
        except BaseException:
            Path(temporary).unlink(missing_ok=True)
            raise
