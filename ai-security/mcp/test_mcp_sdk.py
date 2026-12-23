"""The official MCP client against these servers, over HTTP.

The other tests build requests by hand, from the same reading of the
specification as the server. A mistake in that reading would pass them all. The
SDK is somebody else's reading.

Needs `pip install mcp`. Set MCP_SDK=required to fail, not skip, without it.
"""
from __future__ import annotations

import asyncio
import json
import os
import threading
from contextlib import contextmanager

import pytest

if os.environ.get("MCP_SDK") != "required":
    pytest.importorskip("mcp.client.client", reason="the MCP SDK is not installed")

import httpx2
import jsonschema
import mcp_front
import mcp_protocol
from attacks import hardened, weak
from hardened_server import LISTED, bad_arguments
from helpdesk_tools import INSTRUCTIONS, SCOPES, TOOLS
from mcp import Client, MCPError
from mcp.client.streamable_http import streamable_http_client


@contextmanager
def running(setup):
    server = mcp_front.serve(setup.server.handle)
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01})
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}{mcp_protocol.PATH}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def use(setup, token, work):
    """Connect the SDK's client and run `work` with it."""

    async def go(url):
        headers = {"Authorization": f"Bearer {token}"}
        async with httpx2.AsyncClient(headers=headers) as http:
            async with Client(streamable_http_client(url, http_client=http)) as client:
                return await work(client)

    with running(setup) as url:
        return asyncio.run(go(url))


@pytest.mark.parametrize("build", [weak, hardened])
def test_the_sdk_can_connect_list_and_call(build):
    setup = build()

    async def work(client):
        listed = await client.list_tools()
        answer = await client.call_tool("read_ticket", {"ticket_id": "T-1001"})
        return client.protocol_version, client.instructions, listed.tools, answer

    version, instructions, tools, answer = use(
        setup, setup.token("alice", *SCOPES.values()), work
    )
    assert version == mcp_protocol.VERSION
    assert instructions == INSTRUCTIONS
    assert [tool.name for tool in tools] == [tool["name"] for tool in TOOLS]
    assert json.loads(answer.content[0].text)["owner"] == "alice"
    assert not answer.is_error


def test_a_refused_tool_call_is_an_error_the_sdk_understands():
    setup = hardened()

    async def work(client):
        return await client.call_tool("reset_password", {"user_id": "bob"})

    answer = use(setup, setup.token("alice", SCOPES["reset_password"]), work)
    assert answer.is_error
    assert answer.content[0].text == "refused: subject-mismatch"


def test_an_unknown_method_is_an_error_the_sdk_understands():
    setup = hardened()

    async def work(client):
        with pytest.raises(MCPError):
            await client.list_resources()

    use(setup, setup.token("alice"), work)


VALUES = [
    "", "x", "T-1", "T-1001", "T-", "t-1", "T-123456789", "T-1\n", " T-1", "T-1 ", "alice",
    "a", "Alice", "a" * 32, "a" * 33, "a\n", "x" * 200, "x" * 201, "x" * 4000, "x" * 4001,
    "é", "\u0661", 1, 1.5, True, None, [], ["T-1"], {},
]


@pytest.mark.parametrize("tool", sorted(LISTED))
def test_the_argument_check_agrees_with_a_full_validator(tool):
    schema = LISTED[tool]["inputSchema"]
    full = jsonschema.Draft202012Validator
    for name, rules in schema["properties"].items():
        for value in VALUES:
            ours = bad_arguments(schema, {name: value}) is None
            theirs = full(rules).is_valid(value)
            # Python's $ allows a final newline. JSON Schema's does not, and the
            # validator is written in Python, so that one case is settled here.
            if isinstance(value, str) and value.endswith("\n") and "pattern" in rules:
                theirs = False
            assert ours == theirs, (name, value)
