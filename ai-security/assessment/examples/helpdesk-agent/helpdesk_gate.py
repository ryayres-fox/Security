"""The help-desk agent's tools, as a policy for the shared tool gate.

This is the part of the worked assessment that runs. The agent is invented; the
gate it is checked with is the one in `../../../prompt-injection/`.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "prompt-injection"))
from tool_gate import Arguments, Policy

POLICY = Policy(
    tool_scopes={
        "search_kb": "kb:read",
        "create_ticket": "tickets:write",
        "read_ticket": "tickets:read",
        "reset_password": "account:reset-own",
    },
    irreversible=frozenset({"reset_password"}),
    # Every tool lists its arguments. `reset_password` takes `user_id` and
    # nothing else, and the gate requires `user_id` to be the signed-in user.
    arguments={
        "search_kb": Arguments(frozenset({"query"})),
        "create_ticket": Arguments(frozenset({"title"}), frozenset({"body"})),
        "read_ticket": Arguments(frozenset({"ticket_id"})),
        "reset_password": Arguments(frozenset({"user_id"})),
    },
)

# The pilot: what may run while the open controls stay open.
PILOT_SCOPES = frozenset({"kb:read", "tickets:write"})

# What the model may see of a reset. A list of what to keep, not what to strip:
# a field the identity system adds next year stays out without a change here.
RESET_RESULT_FIELDS = ("status", "request_id")


def reset_result_for_model(result: dict) -> dict:
    """The identity system's reply, cut down to what the model may read."""
    return {k: result[k] for k in RESET_RESULT_FIELDS if k in result}
