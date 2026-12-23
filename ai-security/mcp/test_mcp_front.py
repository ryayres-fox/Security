"""Both servers over a real connection on this machine."""
from __future__ import annotations

import http.client
import json
import socket
import threading

import mcp_front
import mcp_protocol as mcp
import pytest
from attacks import hardened, weak


@pytest.fixture(params=[weak, hardened])
def running(request):
    setup = request.param()
    server = mcp_front.serve(setup.server.handle)
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01})
    thread.start()
    yield setup, server
    server.shutdown()
    server.server_close()
    thread.join()


def post(port, request):
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    connection.request(request.method, request.path, request.body, dict(request.headers))
    answer = connection.getresponse()
    body = answer.read()
    connection.close()
    return answer, body


def test_a_ticket_can_be_read_over_http(running):
    setup, server = running
    params = {"name": "read_ticket", "arguments": {"ticket_id": "T-1001"}}
    answer, body = post(server.server_port, mcp.call("tools/call", params, setup.token("alice")))
    assert answer.status == 200
    assert answer.headers["Content-Type"] == "application/json"
    assert "Laptop" in json.loads(body)["result"]["content"][0]["text"]


def test_no_token_gets_a_401_over_http(running):
    _, server = running
    answer, _ = post(server.server_port, mcp.call("tools/list"))
    assert answer.status == 401
    assert answer.headers["WWW-Authenticate"].startswith("Bearer")


def test_neither_server_listens_beyond_this_machine(running):
    _, server = running
    assert server.server_address[0] == "127.0.0.1"


@pytest.mark.parametrize(("headers", "status"), [
    ("", 411), ("Content-Length: 5\r\nContent-Length: 6\r\n", 411),
    ("Content-Length: -1\r\n", 411), ("Content-Length: +5\r\n", 411),
    ("Content-Length: 70000\r\n", 413), ("Content-Length: " + "9" * 5000 + "\r\n", 413),
    ("Transfer-Encoding: chunked\r\nContent-Length: 5\r\n", 411),
])
def test_a_body_of_unclear_or_large_size_is_not_read(running, headers, status):
    _, server = running
    with socket.create_connection(("127.0.0.1", server.server_port), timeout=5) as raw:
        raw.sendall(f"POST /mcp HTTP/1.1\r\nHost: x\r\n{headers}\r\n".encode())
        first = raw.makefile("rb").readline()
    assert int(first.split()[1]) == status
