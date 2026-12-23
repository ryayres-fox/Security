"""The parts of MCP 2026-07-28 that both servers speak. No security decisions.

Only what a tool server needs: `server/discover`, `tools/list` and `tools/call`
over Streamable HTTP, answered as single JSON objects.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import shared_paths  # noqa: F401
from wire_format import dump

VERSION = "2026-07-28"
META = "io.modelcontextprotocol/"
PATH = "/mcp"
METADATA_PATH = "/.well-known/oauth-protected-resource/mcp"

INVALID_REQUEST, METHOD_NOT_FOUND, INVALID_PARAMS = -32600, -32601, -32602
INTERNAL_ERROR, PARSE_ERROR = -32603, -32700
HEADER_MISMATCH, UNSUPPORTED_VERSION = -32020, -32022


@dataclass(frozen=True)
class Request:
    method: str
    path: str
    headers: tuple[tuple[str, str], ...] = ()
    body: bytes = b""

    def all(self, name: str) -> list[str]:
        return [value for key, value in self.headers if key.lower() == name.lower()]


@dataclass(frozen=True)
class Response:
    status: int
    body: Any = None
    headers: tuple[tuple[str, str], ...] = field(default=())

    def header(self, name: str) -> str | None:
        return next((v for k, v in self.headers if k.lower() == name.lower()), None)

    def encoded(self) -> bytes:
        return b"" if self.body is None else dump(self.body).encode()


Handler = Callable[[Request], Response]


def result(message_id: Any, name: str, **fields: Any) -> Response:
    """A finished result that names the server which made it."""
    body = {
        "resultType": "complete",
        "_meta": {META + "serverInfo": {"name": name, "version": "1.0.0"}},
        **fields,
    }
    return Response(200, {"jsonrpc": "2.0", "id": message_id, "result": body})


def error(status: int, code: int, message: str, message_id: Any = None, data: Any = None,
          headers: tuple[tuple[str, str], ...] = ()) -> Response:
    detail: dict[str, Any] = {"code": code, "message": message}
    if data is not None:
        detail["data"] = data
    body: dict[str, Any] = {"jsonrpc": "2.0", "error": detail}
    if message_id is not None:
        body["id"] = message_id
    return Response(status, body, headers)


def tool_result(message_id: Any, name: str, payload: Any, is_error: bool = False) -> Response:
    text = payload if isinstance(payload, str) else dump(payload)
    return result(
        message_id, name, content=[{"type": "text", "text": text}], isError=is_error
    )


def call(method: str, params: dict[str, Any] | None = None, token: str | None = None,
         extra: tuple[tuple[str, str], ...] = (), message_id: int = 1) -> Request:
    """Build a request the way a correct client does."""
    params = dict(params or {})
    headers = [
        ("Content-Type", "application/json"),
        ("Accept", "application/json, text/event-stream"),
        ("MCP-Protocol-Version", VERSION),
        ("Mcp-Method", method),
    ]
    if "name" in params:
        headers.append(("Mcp-Name", params["name"]))
    if token is not None:
        headers.append(("Authorization", f"Bearer {token}"))
    # A header given in `extra` replaces the correct one.
    replaced = {name.lower() for name, _ in extra}
    headers = [pair for pair in headers if pair[0].lower() not in replaced]
    params["_meta"] = {
        META + "protocolVersion": VERSION,
        META + "clientInfo": {"name": "example-client", "version": "1.0.0"},
        META + "clientCapabilities": {},
    }
    body = {"jsonrpc": "2.0", "id": message_id, "method": method, "params": params}
    return Request("POST", PATH, (*headers, *extra), dump(body).encode())
