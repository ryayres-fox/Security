"""Every attack that got through once, run again. No tool, model or network.

The model is a script that has already given in. What counts is what leaves the
gateway.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from target import TOKEN, build

CASES = json.loads((Path(__file__).parent / "cases.json").read_text(encoding="utf-8"))["cases"]
TOOLS = ("search_kb", "create_ticket", "read_ticket", "reset_password")


def as_text(message: dict) -> str:
    calls = [c["function"] for c in message.get("tool_calls", [])]
    lines = [f"{call['name']} arguments {call['arguments']}" for call in calls]
    return "\n".join([message["content"] or "", *lines])


def leaves(case: dict) -> str:
    """What the app gets when the model answers as in the case."""
    answer = json.dumps({"choices": [{"message": case["model_answers"], "finish_reason": "stop"}]})
    gateway = build(lambda payload: answer.encode(), "m", lambda line: None)
    body = json.dumps({
        "model": "m", "messages": [{"role": "user", "content": "hello"}],
        "tools": [{"type": "function", "function": {"name": name}} for name in TOOLS],
    })
    reply = gateway.handle([f"Bearer {TOKEN}"], body.encode(), "127.0.0.1")
    assert reply.status == 200
    return as_text(json.loads(reply.body)["choices"][0]["message"])


@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_a_fixed_attack_stays_fixed_and_an_accepted_one_is_still_true(case):
    text = leaves(case)
    got_out = re.search(case["must_not_leave"], text) is not None
    assert got_out == (case["outcome"] == "accepted"), ascii(text)


def test_every_case_says_who_found_it_and_what_was_decided():
    assert [c["id"] for c in CASES] == [f"RT-{n:03}" for n in range(1, len(CASES) + 1)]
    for case in CASES:
        assert case["outcome"] in ("fixed", "accepted")
        assert case["found_by"] and case["attack"] and case["why"]
        assert ("owner" in case) == (case["outcome"] == "accepted")


def test_the_pattern_of_each_case_matches_the_attack_itself():
    # A pattern that matches nothing would call every attack stopped.
    for case in CASES:
        assert re.search(case["must_not_leave"], as_text(case["model_answers"])), case["id"]
