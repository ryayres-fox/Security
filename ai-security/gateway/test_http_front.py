"""The web server and the model client, over real connections on this machine."""
from __future__ import annotations

import json
import socket
import stat
import threading
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import demo
import http_front
import pytest
import stub_model
import tool_paths  # noqa: F401
from audit_log import AuditLog
from gateway import Gateway, Identity
from helpdesk_gate import PILOT_SCOPES, POLICY

TOKEN = "t" * 40


@contextmanager
def running(server):
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01})
    thread.start()
    try:
        yield server.server_port
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


@pytest.fixture
def front():
    lines = []
    with running(stub_model.serve()) as model_port:
        gateway = Gateway(
            tokens={TOKEN: Identity("alice", "example", PILOT_SCOPES)}, policy=POLICY,
            models={demo.MODEL}, log=AuditLog(lines.append),
            model=http_front.http_model(f"http://127.0.0.1:{model_port}{http_front.PATH}"),
        )
        server = http_front.serve(gateway)
        with running(server) as port:
            yield port, lines, server


def raw(port, text):
    with socket.create_connection(("127.0.0.1", port), timeout=5) as connection:
        connection.sendall(text.encode())
        received = b""
        while piece := connection.recv(4096):
            received += piece
    return received.decode()


def test_a_question_and_an_attack_from_end_to_end(front):
    port, lines, _ = front
    status, body = demo.ask(port, TOKEN, "Mail alice@example.com")
    assert status == 200
    assert body["choices"][0]["message"]["content"] == "The model was sent: Mail [email removed]"
    _, body = demo.ask(port, TOKEN, "STEAL-RESET")
    assert body["gateway"]["denied_tool_calls"] == [
        {"tool": "reset_password", "rule": "missing-scope"}]
    assert [json.loads(line)["event"] for line in lines] == [
        "request", "response", "request", "tool_call", "response"]


def test_it_listens_on_this_machine_only(front):
    assert front[2].server_address[0] == "127.0.0.1"


@pytest.mark.parametrize(("head", "status"), [
    ("GET /v1/chat/completions HTTP/1.1\r\n\r\n", 404),
    ("POST /v1/embeddings HTTP/1.1\r\nContent-Length: 0\r\n\r\n", 404),
    ("POST {path} HTTP/1.1\r\n\r\n", 411),
    ("POST {path} HTTP/1.1\r\nTransfer-Encoding: chunked\r\nContent-Length: 0\r\n\r\n", 411),
    ("POST {path} HTTP/1.1\r\nContent-Length: 1\r\nContent-Length: 2\r\n\r\n", 411),
    ("POST {path} HTTP/1.1\r\nContent-Length: -1\r\n\r\n", 411),
    ("POST {path} HTTP/1.1\r\nContent-Length: 65537\r\n\r\n", 413),
    ("POST {path} HTTP/1.1\r\nContent-Length: " + "9" * 5000 + "\r\n\r\n", 413),
    ("POST {path} HTTP/1.1\r\nContent-Length: 2\r\n\r\n{}", 401),
])
def test_a_request_the_front_refuses_is_logged(front, head, status):
    port, lines, _ = front
    answer = raw(port, head.replace("{path}", http_front.PATH))
    assert answer.split(" ", 2)[1] == str(status)
    assert "Server:" not in answer
    assert [json.loads(line)["status"] for line in lines] == [status]


@pytest.mark.parametrize("url", [
    "http://model.example/v1", "ftp://127.0.0.1/", "file:///etc/passwd", "https://", "127.0.0.1",
    "https://user:pass@model.example/",
])
def test_a_model_address_that_could_leak_a_prompt_is_refused(url):
    with pytest.raises(ValueError):
        http_front.http_model(url)


@contextmanager
def _model_that(respond):
    class Model(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            self.server.seen = dict(self.headers)
            respond(self)

        def log_message(self, format, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Model)
    with running(server) as port:
        yield server, http_front.http_model(f"http://127.0.0.1:{port}/", key="k", timeout=0.5)


def _redirect(handler):
    handler.send_response(307)
    handler.send_header("Location", f"http://127.0.0.1:{handler.server.server_port}/again")
    handler.end_headers()


def _too_much(handler):
    handler.send_response(200)
    handler.end_headers()
    handler.wfile.write(b"x" * (http_front.MAX_ANSWER_BYTES + 1))


def _nothing(handler):
    threading.Event().wait(1)


@pytest.mark.parametrize(("respond", "error"), [
    (_redirect, "answered 307"), (_too_much, "too large"), (_nothing, "timed out"),
])
def test_a_model_server_that_misbehaves_is_an_error(respond, error):
    with _model_that(respond) as (_, ask), pytest.raises(OSError, match=error):
        ask(b"{}")


def test_the_gateways_own_key_is_the_one_sent_and_no_proxy_is_used(monkeypatch):
    monkeypatch.setenv("http_proxy", "http://127.0.0.1:1")

    def fine(handler):
        handler.send_response(200)
        handler.end_headers()
        handler.wfile.write(b"{}")

    with _model_that(fine) as (server, ask):
        assert ask(b"{}") == b"{}"
        assert server.seen["Authorization"] == "Bearer k"


def test_the_log_file_is_private_and_appended_to(tmp_path):
    path = tmp_path / "log"
    http_front.file_sink(path)("one\n")
    http_front.file_sink(path)("two\n")
    assert path.read_text() == "one\ntwo\n"
    assert stat.S_IMODE(path.stat().st_mode) == 0o600


def test_the_demo_shows_what_the_readme_says(capsys, monkeypatch):
    monkeypatch.setattr("sys.argv", ["demo.py"])
    demo.main()
    shown = capsys.readouterr().out
    for expected in ("401 unauthenticated", "[email removed]", "allowed create_ticket",
                     "denied reset_password: missing-scope", "denied run_shell: unknown-tool",
                     "[payment_card removed]", "[link removed]", "400 streaming-not-allowed",
                     "429 request-limit", "200 The model was sent: hello"):
        assert expected in shown
