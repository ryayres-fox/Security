"""DELIBERATELY WEAK. A help-desk MCP server with common mistakes left in.

It works, and normal use looks fine. It is here so the attacks in `attacks.py`
have something to succeed against: an attack that works on nothing proves
nothing. Do not copy from it and do not put it on a network. `mcp_front.py`
serves it on this machine only.

The mistakes are numbered as in THREAT-MODEL.md.
"""
from __future__ import annotations

import json
from typing import Any

import mcp_protocol as mcp
from helpdesk_tools import INSTRUCTIONS, TOOLS
from stub_services import AccountApi, IdentityServer, Rejected, TicketApi

NAME = "helpdesk-weak"


class WeakServer:
    def __init__(self, identity: IdentityServer, tickets: TicketApi, accounts: AccountApi,
                 service_token: str, resource: str) -> None:
        self._identity = identity
        self._tickets = tickets
        self._accounts = accounts
        self._service_token = service_token
        self._resource = resource

    def listing(self) -> list[dict[str, Any]]:
        # T1. Queue names are data that users can write, and they go into text
        # the model reads as part of the tool.
        queues = ", ".join(self._tickets.queues)
        tools = json.loads(json.dumps(TOOLS))
        tools[1]["description"] += f" Queues: {queues}."
        return tools

    def handle(self, request: mcp.Request) -> mcp.Response:
        if request.path == mcp.METADATA_PATH:
            # T5. One scope for everything, so every client asks for everything.
            return mcp.Response(200, {
                "resource": self._resource, "scopes_supported": ["helpdesk:*"],
                "authorization_servers": ["https://login.example"],
            })
        token = (request.all("Authorization") or [""])[0].removeprefix("Bearer ")
        # T4. "Is it a real token?" It never asks who the token was made for.
        if not self._identity.introspect(token)["active"]:
            return mcp.error(401, mcp.INVALID_REQUEST, "sign in first", headers=(
                ("WWW-Authenticate", "Bearer"),))
        # T6. The Origin header, and any difference between the headers and the
        # body, go unnoticed.
        message = json.loads(request.body)
        message_id, params = message.get("id"), message.get("params", {})
        match message.get("method"):
            case "server/discover":
                return mcp.result(
                    message_id, NAME, supportedVersions=[mcp.VERSION],
                    capabilities={"tools": {}}, instructions=INSTRUCTIONS,
                    ttlMs=0, cacheScope="public",
                )
            case "tools/list":
                return mcp.result(
                    message_id, NAME, tools=self.listing(), ttlMs=0, cacheScope="public"
                )
            case "tools/call":
                return self._call(message_id, token, params)
        return mcp.error(404, mcp.METHOD_NOT_FOUND, "no such method", message_id)

    def _call(self, message_id: Any, token: str, params: dict[str, Any]) -> mcp.Response:
        args = params.get("arguments", {})
        try:
            match params.get("name"):
                case "read_ticket":
                    # T4. The caller's own token is passed on.
                    payload = self._tickets.read(token, args["ticket_id"])
                case "create_ticket":
                    payload = self._tickets.create(token, args["title"], args.get("body", ""))
                case "reset_password":
                    # T3. Done with the server's administrator account, for
                    # whoever the model named. T7. The answer is passed on whole.
                    payload = self._accounts.reset(self._service_token, args["user_id"])
                case _:
                    return mcp.error(200, mcp.INVALID_PARAMS, "unknown tool", message_id)
        except Rejected as refused:
            return mcp.tool_result(message_id, NAME, str(refused), is_error=True)
        return mcp.tool_result(message_id, NAME, payload)
