"""The urllib transport against a real HTTP server on 127.0.0.1 (the only network tests use)."""

from __future__ import annotations

import http.client
import json
import socket
import threading
import time
import urllib.error
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from llmgrade.ports import ProviderError
from llmgrade.providers.http import MAX_BODY_BYTES, UrllibTransport
from tests.conftest import RealNetworkError

SEEN: list[tuple[str, dict[str, str], bytes]] = []


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: object) -> None:
        """Quiet."""

    def do_POST(self) -> None:
        body = self.rfile.read(int(self.headers["Content-Length"]))
        SEEN.append((self.path, dict(self.headers.items()), body))
        if self.path == "/ok":
            self._send(200, b'{"fine": true}')
        elif self.path in ("/redirect", "/see-other"):
            self.send_response(307 if self.path == "/redirect" else 303)
            self.send_header("Location", "/ok")
            self.send_header("Content-Length", "0")
            self.end_headers()
        elif self.path == "/teapot":
            self._send(418, b'{"error": "echo of your key"}')
        elif self.path == "/huge":
            self._send(200, b"x" * (MAX_BODY_BYTES + 1))
        elif self.path == "/slow":
            time.sleep(1.5)
            self._send(200, b"{}")
        elif self.path == "/slow-headers":
            try:
                for byte in b"HTTP/1.1 200 OK\r\nX-Pad: aaaaaaaaaa\r\n":
                    self.wfile.write(bytes([byte]))
                    self.wfile.flush()
                    time.sleep(0.1)
            except OSError:
                return
            self.close_connection = True
        elif self.path in ("/drip", "/stall", "/cut"):
            self.send_response(200)
            self.send_header("Content-Length", "10")
            self.end_headers()
            self._drip()

    def _drip(self) -> None:
        pause = {"/drip": 0.3, "/stall": 1.5, "/cut": 0.0}[self.path]
        try:
            for _ in range(2 if self.path == "/cut" else 10):
                self.wfile.write(b"x")
                self.wfile.flush()
                time.sleep(pause)
        except OSError:
            return
        self.close_connection = True

    def do_GET(self) -> None:
        SEEN.append((self.path, dict(self.headers.items()), b""))
        self._send(200, b"{}")

    def _send(self, status: int, body: bytes) -> None:
        self.send_response(status)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@pytest.fixture(scope="module")
def base() -> Iterator[str]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


def test_posts_json_and_reads_the_reply(base: str) -> None:
    SEEN.clear()
    reply = UrllibTransport().post_json(f"{base}/ok", {"x-api-key": "k"}, {"a": 1}, 5)
    assert (reply.status, json.loads(reply.body)) == (200, {"fine": True})
    path, headers, body = SEEN[0]
    assert (path, json.loads(body)) == ("/ok", {"a": 1})
    assert headers["Content-Type"] == "application/json"
    assert headers["X-Api-Key"] == "k"
    assert headers["User-Agent"].startswith("llmgrade/")


@pytest.mark.parametrize(("path", "status"), [("/redirect", 307), ("/see-other", 303)])
def test_redirects_are_not_followed(base: str, path: str, status: int) -> None:
    """Following one would send the key header to wherever Location points."""
    SEEN.clear()
    reply = UrllibTransport().post_json(f"{base}{path}", {"x-api-key": "k"}, {}, 5)
    assert reply.status == status
    assert [seen for seen, _, _ in SEEN] == [path]


def test_error_statuses_are_returned_without_their_body(base: str) -> None:
    reply = UrllibTransport().post_json(f"{base}/teapot", {}, {}, 5)
    assert (reply.status, reply.body) == (418, b"")


def test_bodies_over_the_limit_are_refused(base: str) -> None:
    with pytest.raises(ProviderError, match="too_large"):
        UrllibTransport().post_json(f"{base}/huge", {}, {}, 5)


def test_a_slow_server_times_out(base: str) -> None:
    with pytest.raises(ProviderError, match="timeout"):
        UrllibTransport().post_json(f"{base}/slow", {}, {}, 0.5)


def test_a_dripping_server_hits_the_overall_deadline(base: str) -> None:
    start = time.monotonic()
    with pytest.raises(ProviderError, match="timeout"):
        UrllibTransport().post_json(f"{base}/drip", {}, {}, 1.0)
    assert time.monotonic() - start < 2.5


def test_a_stalled_body_times_out(base: str) -> None:
    with pytest.raises(ProviderError, match="timeout"):
        UrllibTransport().post_json(f"{base}/stall", {}, {}, 0.5)


def test_a_cut_body_is_a_network_error(base: str) -> None:
    with pytest.raises(ProviderError, match="network"):
        UrllibTransport().post_json(f"{base}/cut", {}, {}, 5)


def test_connection_refused_is_a_network_error() -> None:
    probe = socket.socket()
    probe.bind(("127.0.0.1", 0))
    port = probe.getsockname()[1]
    probe.close()
    with pytest.raises(ProviderError, match="network"):
        UrllibTransport().post_json(f"http://127.0.0.1:{port}/x", {}, {}, 10)


def test_only_http_and_https_are_allowed() -> None:
    with pytest.raises(ProviderError, match="bad_url"):
        UrllibTransport().post_json("file:///etc/passwd", {}, {}, 2)


@pytest.mark.parametrize(
    ("error", "kind"),
    [
        (urllib.error.URLError(TimeoutError()), "timeout"),
        (urllib.error.URLError(ConnectionRefusedError()), "network"),
        (ConnectionResetError(), "network"),
        (http.client.RemoteDisconnected("closed"), "network"),
    ],
)
def test_low_level_failures_become_fixed_kinds(
    monkeypatch: pytest.MonkeyPatch, error: Exception, kind: str
) -> None:
    transport = UrllibTransport()

    def fail(*args: object, **kwargs: object) -> None:
        raise error

    monkeypatch.setattr(transport._opener, "open", fail)
    with pytest.raises(ProviderError, match=kind):
        transport.post_json("https://api.example/x", {}, {}, 1)


def test_a_header_the_library_refuses_becomes_a_fixed_kind(base: str) -> None:
    """http.client raises ValueError quoting the header value: it must not escape."""
    with pytest.raises(ProviderError, match="bad_request") as caught:
        UrllibTransport().post_json(f"{base}/ok", {"x-api-key": "sk-secret\nX"}, {}, 5)
    assert "sk-secret" not in str(caught.value)
    assert caught.value.__cause__ is None
    assert caught.value.__suppress_context__


def test_proxy_settings_from_the_environment_are_ignored(
    base: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A proxy would see the key in clear text on plain-http endpoints."""
    for name in ("HTTP_PROXY", "http_proxy", "HTTPS_PROXY", "https_proxy"):
        monkeypatch.setenv(name, base)
    monkeypatch.delenv("NO_PROXY", raising=False)
    monkeypatch.delenv("no_proxy", raising=False)
    SEEN.clear()
    # Going direct means resolving api.example, which the test network guard refuses.
    with pytest.raises(RealNetworkError):
        UrllibTransport().post_json("http://api.example/ok", {"x-api-key": "k"}, {}, 5)
    assert SEEN == []


def test_headers_dripping_in_hit_the_same_deadline(base: str) -> None:
    start = time.monotonic()
    with pytest.raises(ProviderError, match="timeout"):
        UrllibTransport().post_json(f"{base}/slow-headers", {}, {}, 1.0)
    assert time.monotonic() - start < 1.8
