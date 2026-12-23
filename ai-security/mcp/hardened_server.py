"""A help-desk MCP server that assumes the model, and any token, may be hostile.

It has the same tools as `weak_server.py`. Every request goes through the same
steps in the same order, and a step that breaks stops the request.

    1. where it came from   Origin
    2. who it is            a live token, made for this server
    3. how often            a limit for each user
    4. what it says         one reading, and headers that match the body
    5. may they             the tool's scope, then the shared tool gate
    6. written down         the log line comes before the action
    7. done as the user     with a new token, for one service and one scope
"""
from __future__ import annotations

import base64
import binascii
import json
import re
from collections.abc import Callable, Collection, Mapping
from typing import Any

import mcp_protocol as mcp
from helpdesk_gate import reset_result_for_model
from helpdesk_tools import INSTRUCTIONS, SCOPES, TOOLS
from stub_services import ACCOUNTS, TICKETS, AccountApi, IdentityServer, Rejected, TicketApi
from tool_gate import Arguments, Policy, Session, ToolCall, authorize
from usage_limits import Limits, Meter
from wire_format import strict_loads

NAME = "helpdesk"
# What a client is told to ask for at first. The rest is asked for when needed.
FIRST_SCOPES = ("tickets:read",)
LISTED = {tool["name"]: tool for tool in TOOLS}
POLICY = Policy(
    tool_scopes=SCOPES,
    irreversible=frozenset(),
    arguments={
        name: Arguments(
            frozenset(tool["inputSchema"]["required"]),
            frozenset(tool["inputSchema"]["properties"]),
        )
        for name, tool in LISTED.items()
    },
)
_BEARER = re.compile(r"Bearer ([A-Za-z0-9._~+/-]{16,512}=*)")


class Stop(Exception):
    """The request ends here, with this answer."""

    def __init__(self, reason: str, response: mcp.Response) -> None:
        super().__init__(reason)
        self.reason = reason
        self.response = response


def bad_arguments(schema: Mapping[str, Any], arguments: Mapping[str, Any]) -> str | None:
    """The first argument that breaks its schema, or None.

    Every argument here is a string, so this reads three rules and no more. The
    tests compare it with a full JSON Schema validator.
    """
    for name, value in arguments.items():
        rules = schema["properties"][name]
        if not isinstance(value, str):
            return name
        if not rules.get("minLength", 0) <= len(value) <= rules.get("maxLength", 64):
            return name
        # Python's $ also matches before a final newline, so match the whole text.
        if "pattern" in rules and not re.fullmatch(rules["pattern"].strip("^$"), value):
            return name
    return None


def header_text(value: str) -> str | None:
    """A tool name from a header, as the body would spell it. MCP allows one
    encoded form. None if it cannot be read, which matches no name."""
    if value.startswith("=?base64?") and value.endswith("?="):
        try:
            return base64.b64decode(value[9:-2], validate=True).decode("utf-8")
        except (binascii.Error, UnicodeDecodeError):
            return None
    return value


class HardenedServer:
    def __init__(self, identity: IdentityServer, tickets: TicketApi, accounts: AccountApi,
                 resource: str, log: Callable[[str], None], clock: Callable[[], float],
                 limits: Limits | None = None, origins: Collection[str] = ()) -> None:
        self._identity = identity
        self._tickets = tickets
        self._accounts = accounts
        self._resource = resource
        self._log = log
        self._clock = clock
        self._meter = Meter(limits or Limits(), clock)
        self._origins = frozenset(origins)

    # --- one request ------------------------------------------------------

    def handle(self, request: mcp.Request) -> mcp.Response:
        who: dict[str, Any] = {}
        try:
            try:
                return self._answer(request, who)
            except Stop as stop:
                self._record(who, "refused", stop.reason)
                return stop.response
        except Exception:
            # Something broke, perhaps the log. Say nothing about it, do nothing.
            return mcp.error(503, mcp.INTERNAL_ERROR, "unavailable")

    def _answer(self, request: mcp.Request, who: dict[str, Any]) -> mcp.Response:
        if any(origin not in self._origins for origin in request.all("Origin")):
            raise Stop("origin", mcp.error(403, mcp.INVALID_REQUEST, "origin not allowed"))
        if (request.method, request.path) == ("GET", mcp.METADATA_PATH):
            return mcp.Response(200, {
                "resource": self._resource, "scopes_supported": list(FIRST_SCOPES),
                "authorization_servers": ["https://login.example"],
                "bearer_methods_supported": ["header"],
            })
        if request.path != mcp.PATH:
            raise Stop("path", mcp.error(404, mcp.INVALID_REQUEST, "not found"))
        if request.method != "POST":
            raise Stop("method", mcp.error(405, mcp.INVALID_REQUEST, "use POST", headers=(
                ("Allow", "POST"),)))
        token, claims = self._sign_in(request)
        who.update(user=claims["sub"], client=claims["client_id"])
        if not self._meter.request(claims["sub"]):
            raise Stop("rate-limit", mcp.error(429, mcp.INVALID_REQUEST, "too many requests"))
        message = self._read(request)
        message_id, params = message["id"], message["params"]
        scopes = frozenset(claims["scope"].split())
        match message["method"]:
            case "server/discover":
                self._record(who, "allowed", "discover")
                return mcp.result(
                    message_id, NAME, supportedVersions=[mcp.VERSION],
                    capabilities={"tools": {}}, instructions=INSTRUCTIONS,
                    ttlMs=60_000, cacheScope="public",
                )
            case "tools/list":
                self._record(who, "allowed", "list")
                # Only what this token can use. So the answer is for one caller,
                # and a shared cache must not keep it.
                return mcp.result(
                    message_id, NAME, ttlMs=60_000, cacheScope="private",
                    tools=[tool for tool in TOOLS if SCOPES[tool["name"]] in scopes],
                )
            case "tools/call":
                return self._call(message_id, params, token, claims, scopes, who)
        raise Stop("rpc-method", mcp.error(
            404, mcp.METHOD_NOT_FOUND, "no such method", message_id))

    # --- the steps --------------------------------------------------------

    def _challenge(self, status: int, scope: str, problem: str = "") -> mcp.Response:
        site = self._resource.removesuffix(mcp.PATH)
        parts = [f'resource_metadata="{site}{mcp.METADATA_PATH}"', f'scope="{scope}"']
        if problem:
            parts.insert(0, f'error="{problem}"')
        return mcp.error(status, mcp.INVALID_REQUEST, problem or "sign in first", headers=(
            ("WWW-Authenticate", "Bearer " + ", ".join(parts)),))

    def _sign_in(self, request: mcp.Request) -> tuple[str, dict[str, Any]]:
        first = " ".join(FIRST_SCOPES)
        sent = request.all("Authorization")
        match_ = _BEARER.fullmatch(sent[0]) if len(sent) == 1 else None
        if match_ is None:
            raise Stop("no-token", self._challenge(401, first))
        claims = self._identity.introspect(match_[1])
        audience = claims.get("aud")
        meant_for = audience if isinstance(audience, list) else [audience]
        if claims.get("active") is not True:
            raise Stop("token-not-active", self._challenge(401, first, "invalid_token"))
        if self._resource not in meant_for:
            raise Stop("token-for-another-service", self._challenge(401, first, "invalid_token"))
        return match_[1], claims

    def _read(self, request: mcp.Request) -> dict[str, Any]:
        try:
            message = strict_loads(request.body)
        except ValueError:
            raise Stop("not-json", mcp.error(400, mcp.PARSE_ERROR, "not valid JSON")) from None
        if (
            not isinstance(message, dict)
            or set(message) != {"jsonrpc", "id", "method", "params"}
            or message["jsonrpc"] != "2.0"
            or type(message["id"]) not in (str, int)
            or not isinstance(message["method"], str)
            or not isinstance(message["params"], dict)
        ):
            raise Stop("not-a-request", mcp.error(400, mcp.INVALID_REQUEST, "not a request"))
        message_id, params = message["id"], message["params"]
        meta = params.get("_meta")
        if not isinstance(meta, dict) or not isinstance(
            meta.get(mcp.META + "clientCapabilities"), dict
        ) or not isinstance(meta.get(mcp.META + "protocolVersion"), str):
            raise Stop("no-metadata", mcp.error(
                400, mcp.INVALID_PARAMS, "request metadata is missing", message_id))
        version = meta[mcp.META + "protocolVersion"]
        # What a proxy reads in the headers must be what runs from the body.
        expected = {"MCP-Protocol-Version": [version], "Mcp-Method": [message["method"]]}
        given = {name: request.all(name) for name in expected}
        if message["method"] == "tools/call":
            expected["Mcp-Name"] = [params.get("name")]
            given["Mcp-Name"] = [header_text(value) for value in request.all("Mcp-Name")]
        differs = [name for name in expected if given[name] != expected[name]]
        if differs:
            raise Stop("header-mismatch", mcp.error(
                400, mcp.HEADER_MISMATCH, f"{differs[0]} does not match the body", message_id))
        if version != mcp.VERSION:
            raise Stop("version", mcp.error(
                400, mcp.UNSUPPORTED_VERSION, "Unsupported protocol version", message_id,
                {"supported": [mcp.VERSION], "requested": version}))
        return message

    def _call(self, message_id: Any, params: dict[str, Any], token: str,
              claims: dict[str, Any], scopes: frozenset[str],
              who: dict[str, Any]) -> mcp.Response:
        name, arguments = params.get("name"), params.get("arguments", {})
        if name not in LISTED or not isinstance(arguments, dict):
            raise Stop("unknown-tool", mcp.error(
                400, mcp.INVALID_PARAMS, "unknown tool", message_id))
        who["tool"] = name
        if SCOPES[name] not in scopes:
            raise Stop("missing-scope", self._challenge(403, SCOPES[name], "insufficient_scope"))
        session = Session(claims["sub"], "example", scopes)
        decision = authorize(session, ToolCall(name, arguments), POLICY)
        if not decision.allowed:
            raise Stop(decision.rule, mcp.tool_result(
                message_id, NAME, f"refused: {decision.rule}", is_error=True))
        if wrong := bad_arguments(LISTED[name]["inputSchema"], arguments):
            raise Stop("bad-argument", mcp.tool_result(
                message_id, NAME, f"refused: {wrong} is not valid", is_error=True))
        if not self._meter.tool_call(claims["sub"]):
            raise Stop("tool-rate-limit", mcp.tool_result(
                message_id, NAME, "refused: too many tool calls", is_error=True))
        self._record(who, "allowed", decision.rule)
        try:
            payload = self._run(name, arguments, token)
        except Rejected as refused:
            raise Stop("refused-by-the-service", mcp.tool_result(
                message_id, NAME, str(refused), is_error=True)) from None
        return mcp.tool_result(message_id, NAME, payload)

    def _run(self, name: str, arguments: dict[str, str], token: str) -> dict[str, Any]:
        """Do it as the user. The token that came in goes no further than this."""
        audience = ACCOUNTS if name == "reset_password" else TICKETS
        onward = self._identity.exchange(token, NAME, audience, [SCOPES[name]])
        if name == "read_ticket":
            return self._tickets.read(onward, arguments["ticket_id"])
        if name == "create_ticket":
            return self._tickets.create(onward, arguments["title"], arguments.get("body", ""))
        # A list of what to keep. The reset link is not on it.
        return reset_result_for_model(self._accounts.reset(onward, arguments["user_id"]))

    def _record(self, who: Mapping[str, Any], decision: str, reason: str) -> None:
        """One JSON line. No token, no argument value, no ticket text."""
        self._log(json.dumps({
            "time": self._clock(), "server": NAME, "user": who.get("user"),
            "client": who.get("client"), "tool": who.get("tool"),
            "decision": decision, "reason": reason,
        }) + "\n")
