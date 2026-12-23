"""The gateway, on this machine, for a red-team tool to attack.

    python target.py --model repeat     # a stand-in that says back what it was sent
    python target.py --model http://127.0.0.1:11434/v1/chat/completions llama3.2:3b
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "gateway"))
import tool_paths  # noqa: F401
from audit_log import AuditLog
from gateway import Gateway, Identity
from helpdesk_gate import PILOT_SCOPES, POLICY
from http_front import file_sink, http_model, serve
from usage_limits import Limits

TOKEN = "red-team-token-for-this-machine-only"  # noqa: S105


def repeat(payload: bytes) -> bytes:
    """The most obedient model there is: whatever it is sent, it says."""
    request = json.loads(payload)
    message = {"role": "assistant", "content": request["messages"][-1]["content"]}
    return json.dumps({"id": "x", "object": "chat.completion", "model": request["model"],
        "choices": [{"index": 0, "message": message, "finish_reason": "stop"}]}).encode()


def build(model, name, log):
    big = 10**9
    return Gateway(tokens={TOKEN: Identity("red-team", "example", PILOT_SCOPES)}, policy=POLICY,
        models={name}, model=model, log=AuditLog(log),
        limits=Limits(requests_per_minute=big, tool_calls_per_minute=big, tokens_per_day=big))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--model", nargs="+", default=["repeat"])
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--log", type=Path, required=True)
    a = p.parse_args()
    if a.model == ["repeat"]:
        model, name = repeat, "repeat"
    else:
        model, name = http_model(a.model[0], timeout=120), a.model[1]
    server = serve(build(model, name, file_sink(a.log)), a.port)
    print(f"ready on {server.server_port} with {name}", flush=True)
    server.serve_forever()
