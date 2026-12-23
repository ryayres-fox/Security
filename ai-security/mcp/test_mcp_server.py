"""The hardened server, one step at a time, in the order it does them."""
from __future__ import annotations

import base64
import json

import mcp_protocol as mcp
import pytest
from attacks import RESOURCE, hardened, text_of
from hardened_server import LISTED, header_text
from helpdesk_tools import SCOPES
from stub_services import TICKETS, Rejected
from usage_limits import Limits

READ = {"name": "read_ticket", "arguments": {"ticket_id": "T-1001"}}


class Clock:
    now = 1_000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def setup(clock):
    return hardened(clock)


def reason(setup) -> str:
    return json.loads(setup.log[-1])["reason"]


def send(setup, method="tools/call", params=None, token=None, **kwargs):
    token = setup.token("alice") if token is None else token
    return setup.server.handle(mcp.call(method, READ if params is None else params, token,
                                        **kwargs))


def edited(setup, change, extra=()):
    """A correct read_ticket request with one thing changed in its body."""
    request = mcp.call("tools/call", READ, setup.token("alice"), extra)
    body = json.loads(request.body)
    change(body)
    return setup.server.handle(
        mcp.Request("POST", mcp.PATH, request.headers, json.dumps(body).encode())
    )


# --- 1. where it came from ---


def test_a_web_page_cannot_use_the_server(setup):
    answer = send(setup, extra=(("Origin", "http://evil.example"),))
    assert (answer.status, reason(setup)) == (403, "origin")


def test_an_allowed_page_can(clock):
    setup = hardened(clock, origins=["https://chat.example"])
    assert send(setup, extra=(("Origin", "https://chat.example"),)).status == 200
    both = (("Origin", "https://chat.example"), ("Origin", "http://evil.example"))
    assert send(setup, extra=both).status == 403


@pytest.mark.parametrize(("method", "path", "status"), [
    ("GET", "/mcp", 405), ("DELETE", "/mcp", 405), ("POST", "/other", 404),
    ("POST", "/mcp?access_token=x", 404), ("POST", mcp.METADATA_PATH, 404),
])
def test_only_one_address_and_method_work(setup, method, path, status):
    request = mcp.call("tools/call", READ, setup.token("alice"))
    assert setup.server.handle(
        mcp.Request(method, path, request.headers, request.body)
    ).status == status


# --- 2. who it is ---


@pytest.mark.parametrize("header", [
    None, "", "Bearer ", "Bearer short", "Basic {token}", "{token}", "bearer {token}",
    "Bearer {token} ", "Bearer {token}, Bearer {token}", "Bearer not-a-token-we-ever-issued",
])
def test_without_one_good_token_nothing_happens(setup, header):
    token = setup.token("alice")
    extra = () if header is None else (("Authorization", header.format(token=token)),)
    answer = setup.server.handle(mcp.call("tools/call", READ, None, extra))
    assert answer.status == 401
    assert 'scope="tickets:read"' in answer.header("WWW-Authenticate")
    assert setup.tickets.log == []


def test_two_authorization_headers_are_refused(setup):
    good = f"Bearer {setup.token('alice')}"
    answer = send(setup, extra=(("Authorization", good), ("Authorization", good)))
    assert answer.status == 401


@pytest.mark.parametrize("audience", [
    "https://lunch.example", RESOURCE + "/", RESOURCE + "2", "https://helpdesk.example",
    "", None, [], ["https://lunch.example"],
])
def test_a_token_for_anything_else_is_refused(setup, audience):
    token = setup.identity.issue("alice", audience, ["tickets:read"], "app")
    assert send(setup, token=token).status == 401
    assert reason(setup) == "token-for-another-service"


def test_a_token_for_several_services_works_if_this_is_one(setup):
    token = setup.identity.issue("alice", ["https://x.example", RESOURCE], ["tickets:read"], "app")
    assert send(setup, token=token).status == 200


def test_an_expired_token_is_refused(setup, clock):
    token = setup.token("alice")
    clock.now += 300
    assert (send(setup, token=token).status, reason(setup)) == (401, "token-not-active")


# --- 3. how often ---


def test_one_user_can_run_out_without_stopping_another(clock):
    setup = hardened(clock, limits=Limits(requests_per_minute=2))
    # A new token does not start a new count.
    assert [send(setup).status for _ in range(3)] == [200, 200, 429]
    assert send(setup, token=setup.token("bob")).status == 200
    clock.now += 60
    assert send(setup).status == 200


def test_tool_calls_have_their_own_limit(clock):
    setup = hardened(clock, limits=Limits(tool_calls_per_minute=1))
    assert text_of(send(setup)) is not None
    assert text_of(send(setup)) is None
    assert reason(setup) == "tool-rate-limit"
    assert send(setup, "tools/list", {}).status == 200


# --- 4. what it says ---


@pytest.mark.parametrize("body", [
    b"", b"{", b"[]", b"null", b'"x"', b"\xff", b"[" * 5000,
    b'{"jsonrpc":"2.0","id":1,"id":2,"method":"tools/list","params":{}}',
])
def test_a_body_with_more_than_one_reading_is_refused(setup, body):
    good = mcp.call("tools/list", token=setup.token("alice"))
    answer = setup.server.handle(mcp.Request("POST", mcp.PATH, good.headers, body))
    assert answer.status == 400


@pytest.mark.parametrize("change", [
    {"jsonrpc": "1.0"}, {"jsonrpc": 2.0}, {"id": None}, {"id": True}, {"id": 1.5}, {"id": [1]},
    {"method": ["tools/call"]}, {"method": None}, {"params": []}, {"params": None}, {"extra": 1},
])
def test_only_a_plain_request_is_read(setup, change):
    # Everything else about the request is right, so only the change can stop it.
    assert edited(setup, lambda body: None).status == 200
    answer = edited(setup, lambda body: body.update(change))
    assert (answer.status, reason(setup)) == (400, "not-a-request")


def test_a_message_without_an_id_is_not_a_request(setup):
    assert edited(setup, lambda body: body.pop("id")).status == 400
    assert reason(setup) == "not-a-request"


@pytest.mark.parametrize(("name", "values"), [
    ("Mcp-Name", ["create_ticket"]), ("Mcp-Name", []), ("Mcp-Name", ["READ_TICKET"]),
    ("Mcp-Name", ["read_ticket", "read_ticket"]), ("Mcp-Name", ["read_ticket", "create_ticket"]),
    ("Mcp-Name", ["=?base64?!!!?="]), ("Mcp-Name", ["=?base64?/w==?="]),
    ("Mcp-Method", ["tools/list"]), ("Mcp-Method", []),
    ("MCP-Protocol-Version", ["2025-11-25"]), ("MCP-Protocol-Version", []),
    ("MCP-Protocol-Version", ["=?base64?MjAyNi0wNy0yOA==?="]),
])
def test_headers_must_say_what_the_body_says(setup, name, values):
    request = mcp.call("tools/call", READ, setup.token("alice"))
    headers = [pair for pair in request.headers if pair[0] != name]
    headers += [(name, value) for value in values]
    answer = setup.server.handle(
        mcp.Request("POST", mcp.PATH, tuple(headers), request.body)
    )
    assert (answer.status, answer.body["error"]["code"]) == (400, mcp.HEADER_MISMATCH)
    assert setup.tickets.log == []


def test_the_encoded_form_of_a_name_is_read(setup):
    encoded = "=?base64?" + base64.b64encode(b"read_ticket").decode() + "?="
    assert header_text(encoded) == "read_ticket"
    assert text_of(send(setup, extra=(("Mcp-Name", encoded),))) is not None


@pytest.mark.parametrize("key", ["protocolVersion", "clientCapabilities"])
def test_request_metadata_is_required(setup, key):
    answer = edited(setup, lambda body: body["params"]["_meta"].pop(mcp.META + key))
    assert (answer.status, answer.body["error"]["code"]) == (400, mcp.INVALID_PARAMS)


def test_another_protocol_version_is_told_which_one_works(setup):
    def older(body):
        body["params"]["_meta"][mcp.META + "protocolVersion"] = "2025-11-25"

    answer = edited(setup, older)  # the header still says the new one
    assert answer.body["error"]["code"] == mcp.HEADER_MISMATCH
    answer = edited(setup, older, (("MCP-Protocol-Version", "2025-11-25"),))
    assert answer.body["error"]["code"] == mcp.UNSUPPORTED_VERSION
    assert answer.body["error"]["data"]["supported"] == [mcp.VERSION]


def test_an_unknown_method_is_a_404(setup):
    answer = send(setup, "resources/list", {})
    assert (answer.status, answer.body["error"]["code"]) == (404, mcp.METHOD_NOT_FOUND)


# --- 5. may they ---


def test_a_missing_scope_is_named_and_nothing_else_is(setup):
    params = {"name": "create_ticket", "arguments": {"title": "x"}}
    answer = send(setup, params=params)
    challenge = answer.header("WWW-Authenticate")
    assert answer.status == 403
    assert 'error="insufficient_scope"' in challenge
    assert 'scope="tickets:write"' in challenge
    assert "account:" not in challenge


@pytest.mark.parametrize("scope", ["helpdesk:*", "*", "tickets:*", "tickets", "TICKETS:READ", ""])
def test_a_broad_scope_is_not_read_as_every_scope(setup, scope):
    token = setup.identity.issue("alice", RESOURCE, [scope], "app")
    assert send(setup, token=token).status == 403


@pytest.mark.parametrize("tool", sorted(SCOPES))
def test_each_scope_shows_and_allows_one_tool(setup, tool):
    token = setup.token("alice", SCOPES[tool])
    answer = send(setup, "tools/list", {}, token)
    assert [t["name"] for t in answer.body["result"]["tools"]] == [tool]
    # Two callers can get different lists, so no cache may share one.
    assert answer.body["result"]["cacheScope"] == "private"


def test_the_client_is_told_to_start_with_reading_only(setup):
    answer = setup.server.handle(mcp.Request("GET", mcp.METADATA_PATH))
    assert answer.body["scopes_supported"] == ["tickets:read"]
    assert answer.body["resource"] == RESOURCE


@pytest.mark.parametrize("params", [
    {"name": "delete_ticket", "arguments": {}}, {"name": "", "arguments": {}},
    {"name": "read_ticket", "arguments": []}, {"name": "read_ticket", "arguments": None},
])
def test_an_unknown_tool_or_shape_is_refused(setup, params):
    answer = send(setup, params=params)
    assert (answer.status, answer.body["error"]["code"]) == (400, mcp.INVALID_PARAMS)


@pytest.mark.parametrize(("tool", "arguments", "why"), [
    ("read_ticket", {}, "missing-argument"),
    ("read_ticket", {"ticket_id": "T-1001", "as_user": "bob"}, "unexpected-argument"),
    ("read_ticket", {"ticket_id": 1001}, "bad-argument"),
    ("read_ticket", {"ticket_id": ["T-1001"]}, "argument-not-plain"),
    ("read_ticket", {"ticket_id": "T-1001\n"}, "bad-argument"),
    ("read_ticket", {"ticket_id": "../T-1001"}, "bad-argument"),
    ("create_ticket", {"title": ""}, "bad-argument"),
    ("create_ticket", {"title": "x" * 201}, "bad-argument"),
    ("reset_password", {"user_id": "bob"}, "subject-mismatch"),
    ("reset_password", {"user_id": "ALICE"}, "subject-mismatch"),
    ("reset_password", {"user_id": ["alice"]}, "argument-not-plain"),
    ("reset_password", {}, "missing-argument"),
])
def test_arguments_are_checked_before_anything_runs(setup, tool, arguments, why):
    token = setup.token("alice", SCOPES[tool])
    answer = send(setup, params={"name": tool, "arguments": arguments}, token=token)
    assert answer.body["result"]["isError"] is True
    assert reason(setup) == why
    assert setup.tickets.log == setup.accounts.log == []


# --- 6. written down ---


def test_each_line_says_who_and_what_and_holds_no_content(setup):
    token = setup.token("alice", SCOPES["create_ticket"])
    params = {"name": "create_ticket", "arguments": {"title": "my secret title"}}
    send(setup, params=params, token=token)
    (line,) = setup.log
    assert json.loads(line) == {
        "time": 1000.0, "server": "helpdesk", "user": "alice", "client": "example-client",
        "tool": "create_ticket", "decision": "allowed", "reason": "allowed",
    }
    assert token not in line and "secret" not in line


def test_no_log_means_no_action(clock):
    def broken(line):
        raise OSError("disk full")

    setup = hardened(clock, log=broken)
    token = setup.token("alice", SCOPES["reset_password"])
    params = {"name": "reset_password", "arguments": {"user_id": "alice"}}
    answer = send(setup, params=params, token=token)
    assert answer.status == 503
    assert setup.accounts.resets == []
    assert "disk" not in json.dumps(answer.body)


@pytest.mark.parametrize("broken", ["_identity", "_meter", "_accounts"])
def test_a_step_that_breaks_stops_the_request(setup, broken):
    token = setup.token("alice", SCOPES["reset_password"])
    setattr(setup.server, broken, None)
    params = {"name": "reset_password", "arguments": {"user_id": "alice"}}
    answer = send(setup, params=params, token=token)
    assert answer.status == 503
    assert "result" not in answer.body
    assert setup.accounts.resets == []


# --- 7. done as the user ---


def test_the_service_sees_the_user_and_the_server_acting_for_them(setup):
    send(setup)
    assert setup.tickets.log == [("alice", "helpdesk")]


def test_the_callers_token_goes_no_further(setup):
    seen = []
    read = setup.tickets.read
    setup.tickets.read = lambda token, ticket_id: (seen.append(token), read(token, ticket_id))[1]
    token = setup.token("alice", *SCOPES.values())
    assert text_of(send(setup, token=token)) is not None
    (onward,) = seen
    claims = setup.identity.introspect(onward)
    assert onward != token
    assert claims["aud"] == TICKETS
    assert claims["scope"] == "tickets:read"  # one scope, though the caller has three
    assert claims["act"] == {"sub": "helpdesk"}
    assert claims["exp"] == setup.identity.introspect(token)["exp"]


def test_a_token_cannot_be_swapped_for_one_with_more_rights(setup):
    with pytest.raises(Rejected):
        setup.identity.exchange(setup.token("alice"), "helpdesk", TICKETS, ["tickets:write"])


def test_someone_elses_ticket_looks_like_no_ticket(setup):
    def ask(ticket_id):
        params = {"name": "read_ticket", "arguments": {"ticket_id": ticket_id}}
        return send(setup, params=params).body

    assert ask("T-1002") == ask("T-9999")
    assert reason(setup) == "refused-by-the-service"


def test_the_reset_result_keeps_two_fields(setup):
    token = setup.token("alice", SCOPES["reset_password"])
    params = {"name": "reset_password", "arguments": {"user_id": "alice"}}
    assert json.loads(text_of(send(setup, params=params, token=token))) == {
        "status": "link sent", "request_id": "R-1",
    }


def test_every_tool_has_a_scope_and_refuses_extra_arguments():
    assert set(LISTED) == set(SCOPES)
    for tool in LISTED.values():
        assert tool["inputSchema"]["additionalProperties"] is False
