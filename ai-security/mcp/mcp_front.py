"""A small web server for either MCP server. This machine only.

It reads the request, with a size limit, and hands it over. It decides nothing
else, so a test that calls a server directly meets the same rules.
"""
from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import mcp_protocol as mcp

MAX_BODY_BYTES = 65_536


def _handler(app: mcp.Handler) -> type[BaseHTTPRequestHandler]:
    class Front(BaseHTTPRequestHandler):
        timeout = 10  # seconds to wait for a slow caller

        def _body(self) -> bytes | mcp.Response:
            lengths = self.headers.get_all("Content-Length", [])
            if self.headers.get("Transfer-Encoding") or len(lengths) != 1:
                return mcp.error(411, mcp.INVALID_REQUEST, "send one Content-Length")
            size = lengths[0]
            if not (size.isascii() and size.isdigit()):
                return mcp.error(411, mcp.INVALID_REQUEST, "send one Content-Length")
            # By length first: a number of a thousand digits is not worth reading.
            if len(size) > 9 or int(size) > MAX_BODY_BYTES:
                return mcp.error(413, mcp.INVALID_REQUEST, "too large")
            return self.rfile.read(int(size))

        def _serve(self) -> None:
            body = self._body() if self.command == "POST" else b""
            if isinstance(body, mcp.Response):
                self._send(body)
                return
            headers = tuple(self.headers.items())
            self._send(app(mcp.Request(self.command, self.path, headers, body)))

        do_GET = do_POST = do_DELETE = do_OPTIONS = _serve

        def _send(self, response: mcp.Response) -> None:
            body = response.encoded()
            self.send_response_only(response.status)
            for name, value in response.headers:
                self.send_header(name, value)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: object) -> None:
            """Silent. The hardened server writes its own log."""

    return Front


def serve(app: mcp.Handler, port: int = 0) -> ThreadingHTTPServer:
    """Port 0 picks a free one."""
    server = ThreadingHTTPServer(("127.0.0.1", port), _handler(app))
    server.daemon_threads = True
    return server
