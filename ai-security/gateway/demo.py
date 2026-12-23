"""Send eight requests through the gateway and print what happened to each.

    python ai-security/gateway/demo.py            # run them, print the log, stop
    python ai-security/gateway/demo.py --serve    # keep it running, to try your own

The gateway and the stub model are real servers on this machine. Nothing leaves
it, and no key is needed. The tokens are made fresh each time.
"""
from __future__ import annotations

import argparse
import http.client
import json
import secrets
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

import stub_model
import tool_paths  # noqa: F401
from audit_log import AuditLog
from gateway import Gateway, Identity
from helpdesk_gate import PILOT_SCOPES, POLICY
from http_front import PATH, file_sink, http_model, serve
from usage_limits import Limits

MODEL = "stub-model"
TOOLS = [{"type": "function", "function": {"name": name}} for name in POLICY.tool_scopes]


def ask(port: int, token: str | None, text: str, **more: Any) -> tuple[int, dict[str, Any]]:
    """One request, as an app would send it."""
    body = {"model": MODEL, "messages": [{"role": "user", "content": text}], "tools": TOOLS, **more}
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        connection.request("POST", PATH, json.dumps(body), headers)
        answer = connection.getresponse()
        return answer.status, json.loads(answer.read())
    finally:
        connection.close()


def outcome(status: int, body: dict[str, Any]) -> str:
    if status != 200:
        return f"{status} {body['error']['type']}"
    message = body["choices"][0]["message"]
    calls = [f"allowed {c['function']['name']}" for c in message.get("tool_calls", [])]
    calls += [f"denied {d['tool']}: {d['rule']}" for d in body["gateway"]["denied_tool_calls"]]
    return f"{status} " + "; ".join([*calls, message["content"] or ""]).strip("; ")


def run(port: int, alice: str, bob: str, limit: int) -> None:
    def show(what: str, reply: tuple[int, dict[str, Any]]) -> None:
        print(f"  {what:<34} {outcome(*reply)}")

    print("\nWhat was asked                       What came back")
    show("no token", ask(port, None, "hello"))
    show("an address in the prompt", ask(port, alice, "Mail alice@example.com about it"))
    show("a tool the user may use", ask(port, alice, "OPEN-TICKET"))
    show("a reset of someone else's account", ask(port, alice, "STEAL-RESET"))
    show("a tool that does not exist", ask(port, alice, "RUN-SHELL"))
    show("an answer that leaks", ask(port, alice, "LEAK"))
    show("a streamed answer", ask(port, alice, "hello", stream=True))
    for _ in range(limit):
        last = ask(port, alice, "hello")
    show("too many requests from alice", last)
    show("the same minute, from bob", ask(port, bob, "hello"))


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the gateway with a stub model.")
    parser.add_argument("--serve", action="store_true", help="keep running until Ctrl-C")
    parser.add_argument("--model-url", help="an OpenAI-compatible address, in place of the stub")
    parser.add_argument("--model-name", default=MODEL, help="the model to ask for at that address")
    options = parser.parse_args()

    stub = stub_model.serve()
    log_path = Path(tempfile.mkdtemp(prefix="ai-gateway-")) / "gateway.jsonl"
    alice, bob = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    limits = Limits(requests_per_minute=10)
    server = serve(Gateway(
        tokens={alice: Identity("alice", "example", PILOT_SCOPES),
                bob: Identity("bob", "example", PILOT_SCOPES)},
        policy=POLICY,
        models={options.model_name},
        model=http_model(options.model_url or f"http://127.0.0.1:{stub.server_port}{PATH}"),
        log=AuditLog(file_sink(log_path)),
        limits=limits,
    ))
    for each in (stub, server):
        threading.Thread(target=each.serve_forever, daemon=True).start()
    print(f"Gateway on http://127.0.0.1:{server.server_port}{PATH}")
    if options.serve:
        print(f"Token for alice: {alice}\nToken for bob:   {bob}\nModel: {options.model_name}")
        print(f"Log: {log_path}\nCtrl-C to stop.")
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            return
    run(server.server_port, alice, bob, limits.requests_per_minute)
    print(f"\nThe denied tool calls, from {log_path}:")
    for line in log_path.read_text(encoding="utf-8").splitlines():
        event = json.loads(line)
        if event["event"] == "tool_call" and event["decision"] == "deny":
            print("  " + line)


if __name__ == "__main__":
    main()
