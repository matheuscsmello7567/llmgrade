"""POSTs JSON with the standard library, with the limits a judge call needs.

- Redirects are never followed: one would carry the API key header to another host.
- Error bodies are not read: a provider may echo the request, key included.
- One deadline covers the whole exchange, also against a server that drips a byte at a time.
- Replies are capped at MAX_BODY_BYTES.
- Proxy settings are ignored.
"""

from __future__ import annotations

import http.client
import json
import threading
import urllib.error
import urllib.request
from typing import Any
from urllib.parse import urlsplit

from llmgrade import __version__
from llmgrade.ports import HttpReply, ProviderError

MAX_BODY_BYTES = 1024 * 1024
_CHUNK = 64 * 1024


class _NoRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None


class UrllibTransport:
    def __init__(self) -> None:
        # No proxies from the environment or the registry: one would see plain-http keys.
        self._opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirects)

    def post_json(
        self, url: str, headers: dict[str, str], payload: dict[str, Any], timeout: float
    ) -> HttpReply:
        if urlsplit(url).scheme not in ("http", "https"):
            raise ProviderError("bad_url")
        request = urllib.request.Request(  # noqa: S310 - scheme checked above
            url,
            data=json.dumps(payload).encode(),
            headers={
                **headers,
                "Content-Type": "application/json",
                "User-Agent": f"llmgrade/{__version__}",
            },
            method="POST",
        )
        # One deadline for the whole exchange: DNS, connect, TLS, headers and body. Socket
        # timeouts apply per read, so a server dripping bytes would never trip them; the
        # exchange runs in a daemon thread and is abandoned when the deadline passes (it
        # dies with the process; at most max_calls of them).
        outcome: list[HttpReply | BaseException] = []

        def work() -> None:
            try:
                outcome.append(self._exchange(request, timeout))
            except BaseException as error:  # handed to the caller below
                outcome.append(error)

        worker = threading.Thread(target=work, name="llmgrade-http", daemon=True)
        worker.start()
        worker.join(timeout)
        if not outcome:
            raise ProviderError("timeout")
        result = outcome[0]
        if isinstance(result, BaseException):
            raise result
        return result

    def _exchange(self, request: urllib.request.Request, timeout: float) -> HttpReply:
        try:
            with self._opener.open(request, timeout=timeout) as response:
                status = response.status
                body = _read(response)
        except urllib.error.HTTPError as error:
            error.close()
            return HttpReply(error.code, b"")
        except urllib.error.URLError as error:
            timed_out = isinstance(error.reason, TimeoutError)
            raise ProviderError("timeout" if timed_out else "network") from error
        except TimeoutError as error:
            raise ProviderError("timeout") from error
        except (OSError, http.client.HTTPException) as error:
            raise ProviderError("network") from error
        except (ValueError, UnicodeError):
            # http.client refuses a header and quotes its value: drop the original error.
            raise ProviderError("bad_request") from None
        return HttpReply(status, body)


def _read(response: Any) -> bytes:
    chunks: list[bytes] = []
    size = 0
    while True:
        chunk = response.read1(_CHUNK)
        if not chunk:
            if response.length:  # the server closed before the declared length
                raise ProviderError("network")
            return b"".join(chunks)
        size += len(chunk)
        if size > MAX_BODY_BYTES:
            raise ProviderError("too_large")
        chunks.append(chunk)
