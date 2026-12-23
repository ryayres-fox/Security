"""The web server in front of the gateway, and the client behind it.

Both are small on purpose. The server listens on this machine only, takes one
path, and closes the connection after each answer. The client sends to one
address, follows no redirect and reads no proxy setting, because either could
send a prompt somewhere else.
"""
from __future__ import annotations

import http.client
import ssl
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from gateway import Gateway, Reply

PATH = "/v1/chat/completions"
LOOPBACK = ("127.0.0.1", "::1", "localhost")
MAX_ANSWER_BYTES = 1_048_576


def http_model(url: str, key: str | None = None, timeout: float = 30.0) -> Callable[[bytes], bytes]:
    """A client for one OpenAI-compatible address. `key` is the gateway's own.

    The caller's token is never sent on, and this key is never sent back.
    """
    parts = urlsplit(url)
    host = parts.hostname
    if parts.username or not host or parts.scheme not in ("http", "https"):
        raise ValueError("the model address must be a plain http or https URL")
    if parts.scheme == "http" and host not in LOOPBACK:
        raise ValueError("http is allowed on this machine only. Use https")
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = f"Bearer {key}"

    def ask(payload: bytes) -> bytes:
        if parts.scheme == "https":
            connection: http.client.HTTPConnection = http.client.HTTPSConnection(
                host, parts.port, timeout=timeout, context=ssl.create_default_context()
            )
        else:
            connection = http.client.HTTPConnection(host, parts.port, timeout=timeout)
        try:
            connection.request("POST", parts.path or PATH, payload, headers)
            answer = connection.getresponse()
            if answer.status != 200:
                raise OSError(f"the model server answered {answer.status}")
            body = answer.read(MAX_ANSWER_BYTES + 1)
        finally:
            connection.close()
        if len(body) > MAX_ANSWER_BYTES:
            raise OSError("the answer is too large")
        return body

    return ask


def file_sink(path: Path) -> Callable[[str], None]:
    """Append each line to a file that only its owner can read."""
    path.touch(mode=0o600)

    def write(line: str) -> None:
        with path.open("a", encoding="utf-8") as log:
            log.write(line)

    return write


def _handler(gateway: Gateway) -> type[BaseHTTPRequestHandler]:
    class Front(BaseHTTPRequestHandler):
        timeout = 10  # seconds to wait for a slow caller

        def do_POST(self) -> None:
            self._send(self._answer())

        def do_GET(self) -> None:
            self._send(gateway.refuse(404, "not-found", self.client_address[0]))

        def _answer(self) -> Reply:
            source = self.client_address[0]
            if self.path != PATH:
                return gateway.refuse(404, "not-found", source)
            lengths = self.headers.get_all("Content-Length", [])
            if self.headers.get("Transfer-Encoding") or len(lengths) != 1:
                return gateway.refuse(411, "length-required", source)
            if not (lengths[0].isascii() and lengths[0].isdigit()):
                return gateway.refuse(411, "length-required", source)
            # Compared before anything is read, and by length first: a number
            # with thousands of digits is not worth converting.
            if len(lengths[0]) > 9 or int(lengths[0]) > gateway.limits.max_body_bytes:
                return gateway.refuse(413, "body-too-large", source)
            body = self.rfile.read(int(lengths[0]))
            return gateway.handle(self.headers.get_all("Authorization", []), body, source)

        def _send(self, reply: Reply) -> None:
            self.send_response_only(reply.status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(reply.body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(reply.body)

        def log_message(self, format: str, *args: object) -> None:
            """Silent. The gateway writes the log, in one format."""

    return Front


def serve(gateway: Gateway, port: int = 0) -> ThreadingHTTPServer:
    """A server on this machine only. Port 0 picks a free one."""
    server = ThreadingHTTPServer(("127.0.0.1", port), _handler(gateway))
    server.daemon_threads = True
    return server
