"""Reads chat-completion requests and answers, strictly.

Both directions work the same way: read the JSON, pick out the fields this
gateway knows, and build a new object from them. A field it does not know is
refused in a request and left out of an answer. What is sent on is what was
inspected, because nothing else is copied across.
"""
from __future__ import annotations

import json
import re
from collections.abc import Callable, Collection, Mapping
from typing import Any

from usage_limits import Limits

MAX_DEPTH = 32
_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")
_ROLE_FIELDS = {
    "system": {"role", "content"},
    "user": {"role", "content"},
    "assistant": {"role", "content", "tool_calls"},
    "tool": {"role", "content", "tool_call_id"},
}
_REQUEST_FIELDS = {
    "model", "messages", "max_tokens", "temperature", "top_p", "stream", "tools", "tool_choice",
}


class Refusal(Exception):
    """The request stops here. `reason` is for the caller and for the log."""

    def __init__(self, status: int, reason: str) -> None:
        super().__init__(reason)
        self.status = status
        self.reason = reason


def _no_repeats(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    found = dict(pairs)
    if len(found) != len(pairs):
        raise ValueError("a key appears twice")
    return found


def _no_constants(name: str) -> None:
    raise ValueError(f"{name} is not JSON")


def _check_depth(value: Any, left: int = MAX_DEPTH) -> None:
    if left == 0:
        raise ValueError("nested too deeply")
    if isinstance(value, dict | list):
        for item in value.values() if isinstance(value, dict) else value:
            _check_depth(item, left - 1)


def strict_loads(text: str | bytes) -> Any:
    """JSON with one reading. Raises ValueError for anything else.

    A repeated key is refused because parsers differ on which one counts, and
    the model server may not pick the one that was inspected.
    """
    try:
        text = text.decode("utf-8") if isinstance(text, bytes) else text
        value = json.loads(text, object_pairs_hook=_no_repeats, parse_constant=_no_constants)
        _check_depth(value)
    except RecursionError:
        raise ValueError("nested too deeply") from None
    return value


def dump(value: Any) -> str:
    return json.dumps(value, separators=(",", ":"))


def map_text(value: Any, change: Callable[[str], str]) -> Any:
    """Apply `change` to every string value. Refuse a key that it would change."""
    if isinstance(value, str):
        return change(value)
    if isinstance(value, list):
        return [map_text(v, change) for v in value]
    if isinstance(value, dict):
        if any(change(k) != k for k in value):
            raise Refusal(400, "content-not-inspectable")
        return {k: map_text(v, change) for k, v in value.items()}
    return value


def _need(condition: bool, reason: str = "invalid-request") -> None:
    if not condition:
        raise Refusal(400, reason)


def _is_id(value: Any) -> bool:
    return isinstance(value, str) and _ID.fullmatch(value) is not None


def _text(content: Any) -> str:
    """A message's content as one string. Images and files cannot be inspected."""
    if isinstance(content, str):
        return content
    _need(isinstance(content, list))
    for part in content:
        _need(isinstance(part, dict) and set(part) == {"type", "text"}, "content-not-inspectable")
        _need(part["type"] == "text" and isinstance(part["text"], str), "content-not-inspectable")
    return "\n".join(part["text"] for part in content)


def _past_call(call: Any) -> dict[str, Any]:
    """A tool call from earlier in the conversation, its arguments read as JSON.

    Read, because an escape such as "\\u0040" hides an address from a pattern
    while the arguments are still a string inside a string.
    """
    _need(isinstance(call, dict) and set(call) == {"id", "type", "function"})
    function = call["function"]
    _need(call["type"] == "function" and _is_id(call["id"]) and isinstance(function, dict))
    _need(set(function) == {"name", "arguments"} and _is_id(function["name"]))
    _need(isinstance(function["arguments"], str))
    try:
        arguments = strict_loads(function["arguments"])
    except ValueError:
        raise Refusal(400, "invalid-request") from None
    _need(isinstance(arguments, dict))
    return {"id": call["id"], "type": "function",
            "function": {"name": function["name"], "arguments": arguments}}


def _message(message: Any) -> dict[str, Any]:
    _need(isinstance(message, dict) and isinstance(message.get("role"), str))
    role = message["role"]
    _need(role in _ROLE_FIELDS)
    _need(set(message) <= _ROLE_FIELDS[role], "field-not-allowed")
    clean: dict[str, Any] = {"role": role}
    if role == "assistant" and message.get("tool_calls") is not None:
        _need(isinstance(message["tool_calls"], list) and message["tool_calls"] != [])
        clean["tool_calls"] = [_past_call(c) for c in message["tool_calls"]]
        clean["content"] = None if message.get("content") is None else _text(message["content"])
    else:
        clean["content"] = _text(message.get("content"))
    if role == "tool":
        _need(_is_id(message.get("tool_call_id")))
        clean["tool_call_id"] = message["tool_call_id"]
    return clean


def _offered_tool(tool: Any, known: Collection[str]) -> dict[str, Any]:
    _need(isinstance(tool, dict) and set(tool) == {"type", "function"})
    _need(tool["type"] == "function")
    function = tool["function"]
    _need(isinstance(function, dict) and set(function) <= {"name", "description", "parameters"})
    _need(_is_id(function.get("name")))
    _need(function["name"] in known, "tool-not-allowed")
    _need(isinstance(function.get("description", ""), str))
    _need(isinstance(function.get("parameters", {}), dict))
    return {"type": "function", "function": function}


def _number(value: Any, low: float, high: float) -> bool:
    return type(value) in (int, float) and low <= value <= high


def parse_request(
    body: bytes, limits: Limits, models: Collection[str], tools: Collection[str]
) -> dict[str, Any]:
    """The request as a new object made only of known fields, or a Refusal."""
    try:
        given = strict_loads(body)
    except ValueError:
        raise Refusal(400, "invalid-request") from None
    _need(isinstance(given, dict))
    _need(set(given) <= _REQUEST_FIELDS, "field-not-allowed")
    # An answer sent in pieces reaches the reader before it can be inspected.
    _need(given.get("stream", False) is False, "streaming-not-allowed")
    _need(isinstance(given.get("model"), str) and given["model"] in models, "model-not-allowed")
    messages = given.get("messages")
    _need(isinstance(messages, list) and 1 <= len(messages) <= limits.max_messages)
    cap = given.get("max_tokens", limits.max_tokens_per_answer)
    _need(type(cap) is int and 1 <= cap <= limits.max_tokens_per_answer)

    clean: dict[str, Any] = {
        "model": given["model"],
        "messages": [_message(m) for m in messages],
        "max_tokens": cap,
        "stream": False,
    }
    for name, high in (("temperature", 2), ("top_p", 1)):
        if name in given:
            _need(_number(given[name], 0, high))
            clean[name] = given[name]
    if "tools" in given:
        _need(isinstance(given["tools"], list) and given["tools"] != [])
        clean["tools"] = [_offered_tool(t, tools) for t in given["tools"]]
    if "tool_choice" in given:
        _need(given["tool_choice"] in ("auto", "none", "required"))
        clean["tool_choice"] = given["tool_choice"]
    return clean


def request_bytes(request: Mapping[str, Any]) -> bytes:
    """The request as it goes to the model, tool arguments written back as text."""
    messages = []
    for message in request["messages"]:
        if "tool_calls" in message:
            calls = [
                {**c, "function": {**c["function"], "arguments": dump(c["function"]["arguments"])}}
                for c in message["tool_calls"]
            ]
            message = {**message, "tool_calls": calls}
        messages.append(message)
    return dump({**request, "messages": messages}).encode()


def _reported(usage: Any, name: str) -> int:
    value = usage.get(name) if isinstance(usage, dict) else None
    return value if type(value) is int and value > 0 else 0


def parse_answer(raw: bytes) -> dict[str, Any]:
    """The parts of the model server's answer that go further. ValueError if odd.

    Everything here is untrusted. The text and the tool calls are returned as
    they came, for the caller to inspect.
    """
    given = strict_loads(raw)
    choices = given.get("choices") if isinstance(given, dict) else None
    if not isinstance(choices, list) or len(choices) != 1 or not isinstance(choices[0], dict):
        raise ValueError("expected one choice")
    message = choices[0].get("message")
    if not isinstance(message, dict):
        raise ValueError("no message")
    content, calls = message.get("content"), message.get("tool_calls")
    if not isinstance(content, str | None) or not isinstance(calls, list | None):
        raise ValueError("unexpected message shape")
    usage = given.get("usage")
    return {
        "content": content,
        "tool_calls": calls or [],
        "cut_short": choices[0].get("finish_reason") == "length",
        "prompt_tokens": _reported(usage, "prompt_tokens"),
        "completion_tokens": _reported(usage, "completion_tokens"),
    }
