"""The gateway's log: one JSON object to a line, with a fixed set of fields.

The writer refuses an event that has a field or a value `FIELDS` does not
describe. That keeps prompts, answers and tokens out of the log: there is no
field one would fit in. It also means a detection rule can rely on the shape.
LOG-FORMAT.md describes the same fields, and a test compares the two.
"""
from __future__ import annotations

import ipaddress
import json
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

import tool_paths  # noqa: F401
from inspection import SHAPES, SIGNAL_NAMES, UNSEEN

SCHEMA = "ai-gateway/2"

# Why a request was refused. The caller sees the same word.
REASONS = frozenset({
    "unauthenticated", "not-found", "length-required", "body-too-large",
    "request-limit", "token-limit", "invalid-request", "field-not-allowed",
    "streaming-not-allowed", "model-not-allowed", "tool-not-allowed",
    "content-not-inspectable", "model-error", "gateway-error",
})

# Why a tool call was allowed or denied. The first nine and "allowed" are the
# tool gate's own names.
RULES = frozenset({
    "unknown-tool", "missing-scope", "unexpected-argument", "missing-argument",
    "argument-not-plain", "subject-mismatch", "egress-not-allowlisted",
    "unconfirmed-irreversible-action", "unissued-confirmation-token", "allowed",
    "unreadable-call", "tool-call-limit", "tool-not-offered",
})

_NAME = re.compile(r"[A-Za-z0-9._@-]{1,128}")
_MODEL_NAME = re.compile(r"[A-Za-z0-9._@:/-]{1,128}")  # such as `library/llama3.2:3b`
_TIME = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z")
_REQUEST_ID = re.compile(r"[0-9a-f]{32}")


def is_name(value: Any) -> bool:
    return isinstance(value, str) and _NAME.fullmatch(value) is not None


def is_model_name(value: Any) -> bool:
    return isinstance(value, str) and _MODEL_NAME.fullmatch(value) is not None


def _matches(pattern: re.Pattern[str]) -> Callable[[Any], bool]:
    return lambda v: isinstance(v, str) and pattern.fullmatch(v) is not None


def _one_of(*values: str) -> Callable[[Any], bool]:
    return lambda v: isinstance(v, str) and v in values


def _count(value: Any) -> bool:
    return type(value) is int and value >= 0


def _or_none(check: Callable[[Any], bool]) -> Callable[[Any], bool]:
    return lambda v: v is None or check(v)


def _address(value: Any) -> bool:
    try:
        return isinstance(value, str) and bool(ipaddress.ip_address(value))
    except ValueError:
        return False


def _redactions(value: Any) -> bool:
    kinds = {*SHAPES, UNSEEN}
    return isinstance(value, Mapping) and all(k in kinds and _count(n) for k, n in value.items())


def _signal_list(value: Any) -> bool:
    known = {f"{role}:{name}" for role in ("user", "tool") for name in SIGNAL_NAMES}
    return isinstance(value, list) and set(value) <= known


_COMMON = {
    "schema": _one_of(SCHEMA),
    "time": _matches(_TIME),
    "event": _one_of("request", "tool_call", "response"),
    "request_id": _matches(_REQUEST_ID),
    "source_ip": _address,
    "subject": _or_none(is_name),
    "tenant": _or_none(is_name),
    "decision": _one_of("allow", "deny"),
}
FIELDS: dict[str, dict[str, Callable[[Any], bool]]] = {
    "request": {
        **_COMMON,
        "reason": _or_none(_one_of(*REASONS)),
        "status": _or_none(_count),
        "model": _or_none(is_model_name),
        "prompt_tokens_estimate": _count,
        "redactions": _redactions,
        "signals": _signal_list,
        "signals_in_history": _signal_list,
    },
    "tool_call": {
        **_COMMON,
        "tool": is_name,
        "rule": _one_of(*RULES),
        "redactions": _redactions,
    },
    "response": {
        **_COMMON,
        "reason": _or_none(_one_of(*REASONS)),
        "status": _count,
        "model": _or_none(is_model_name),
        "tokens_counted": _count,
        "redactions": _redactions,
        "links_removed": _count,
        "tool_calls_allowed": _count,
        "tool_calls_denied": _count,
        "duration_ms": _count,
    },
}


class LogError(RuntimeError):
    """The event could not be written. The gateway must not carry on."""


@dataclass(frozen=True)
class AuditLog:
    """`sink` takes one line. It must raise if the line was not written."""

    sink: Callable[[str], None]

    def write(self, event: Mapping[str, Any]) -> None:
        fields = FIELDS.get(event.get("event", ""))
        if fields is None or set(event) != set(fields):
            raise LogError("event does not have the documented fields")
        if wrong := sorted(k for k, check in fields.items() if not check(event[k])):
            raise LogError(f"event has a value the format does not allow in {wrong}")
        try:
            self.sink(json.dumps(event, separators=(",", ":")) + "\n")
        except Exception as error:
            raise LogError("the log could not be written") from error
