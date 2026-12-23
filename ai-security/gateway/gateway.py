"""One place between an app and a model, where every rule is code.

A request goes through these steps in this order. Any step can stop it, and a
step that breaks stops it too:

    1  who is asking          a token the gateway knows, or 401
    2  how much they may use  requests, tokens and tool calls for each identity
    3  what is being sent     known fields only, personal data, secrets and text
                              that no person can see removed
    4  the model              the only step that is not trusted to be right
    5  what came back         personal data, secrets and outside links removed
    6  each tool call         checked by the shared tool gate, as the user
    7  the log                written before anything is passed on

The model's answer is a request, not a decision. Nothing in it can change who
the user is, what they may do, or what gets logged.
"""
from __future__ import annotations

import hashlib
import secrets
import threading
import time
from collections import Counter
from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from typing import Any

import tool_paths  # noqa: F401
from audit_log import SCHEMA, AuditLog, is_model_name, is_name
from inspection import UNSEEN, redact, remove_links, remove_unseen, signals
from tool_gate import (
    ALLOWED_EGRESS_HOSTS,
    Policy,
    Session,
    ToolCall,
    authorize,
    confirmation_token_for,
)
from usage_limits import Limits, Meter, estimate_tokens
from wire_format import (
    Refusal,
    dump,
    map_text,
    parse_answer,
    parse_request,
    request_bytes,
    strict_loads,
)

APPROVAL_SECONDS = 600.0
MIN_TOKEN_LENGTH = 32


@dataclass(frozen=True)
class Identity:
    """Who a token stands for. Set by the operator, never by a request."""

    subject: str
    tenant: str
    scopes: frozenset[str]

    def __post_init__(self) -> None:
        if not is_name(self.subject) or not is_name(self.tenant):
            raise ValueError("subject and tenant must be plain names")

    @property
    def key(self) -> str:
        return dump([self.tenant, self.subject])


@dataclass(frozen=True)
class Reply:
    status: int
    body: bytes


class Approvals:
    """A person's yes to one exact call. It works once, for ten minutes."""

    def __init__(self, clock: Callable[[], float]) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        self._until: dict[str, float] = {}

    def grant(self, identity: Identity, tool: str, arguments: dict[str, Any]) -> None:
        """Called by the page where a person approves. No request can reach it."""
        token = confirmation_token_for(_session(identity), ToolCall(tool, arguments))
        with self._lock:
            self._until[token] = self._clock() + APPROVAL_SECONDS

    def held(self, token: str) -> bool:
        """Whether there is one to spend. `spend` decides if it is still good."""
        with self._lock:
            return token in self._until

    def spend(self, token: str) -> bool:
        """True once, while it is in date, even if two callers arrive together."""
        with self._lock:
            return self._until.pop(token, 0.0) > self._clock()


def _session(identity: Identity, tokens: frozenset[str] = frozenset()) -> Session:
    return Session(identity.subject, identity.tenant, identity.scopes, tokens)


@dataclass
class _Exchange:
    """What is known about one request so far. It feeds the log."""

    source_ip: str
    started: float
    request_id: str = field(default_factory=lambda: secrets.token_hex(16))
    identity: Identity | None = None
    model: str | None = None
    accepted: bool = False
    offered: frozenset[str] = frozenset()
    prompt_tokens: int = 0
    tokens_counted: int = 0
    redactions: Counter[str] = field(default_factory=Counter)
    signals: set[str] = field(default_factory=set)
    signals_in_history: set[str] = field(default_factory=set)
    links_removed: int = 0
    allowed: int = 0
    denied: int = 0


class Gateway:
    """`model` takes the request as bytes and returns the answer as bytes.

    It must raise if there was no good answer.
    """

    def __init__(
        self,
        *,
        tokens: Mapping[str, Identity],
        policy: Policy,
        models: Collection[str],
        model: Callable[[bytes], bytes],
        log: AuditLog,
        limits: Limits | None = None,
        link_hosts: Collection[str] = ALLOWED_EGRESS_HOSTS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if unlisted := set(policy.tool_scopes) - set(policy.arguments):
            raise ValueError(f"the policy does not list the arguments of {sorted(unlisted)}")
        if any(len(token) < MIN_TOKEN_LENGTH for token in tokens):
            raise ValueError(f"a token must have at least {MIN_TOKEN_LENGTH} characters")
        if unnamed := [name for name in models if not is_model_name(name)]:
            raise ValueError(f"the log cannot hold the model name {unnamed[0]!r}")
        self._identities = {_digest(token): identity for token, identity in tokens.items()}
        self._policy = policy
        self._models = frozenset(models)
        self._model = model
        self._log = log
        self._link_hosts = frozenset(link_hosts)
        self._clock = clock
        self.limits = limits or Limits()
        self._meter = Meter(self.limits, clock)
        self.approvals = Approvals(clock)

    def handle(self, authorization: list[str], body: bytes, source_ip: str) -> Reply:
        """Answer one request. Never raises, and never passes on what it could
        not check. `authorization` is every Authorization header that was sent."""
        ex = _Exchange(source_ip, self._clock())
        try:
            request = self._admit(ex, authorization, body)
            answer = self._ask(ex, request)
            reply = self._check_answer(ex, answer)
            self._log_response(ex, 200, None)
            return reply
        except Refusal as refusal:
            return self._refuse(ex, refusal.status, refusal.reason)
        except Exception:  # a broken check is a refusal, whatever broke
            return self._refuse(ex, 503, "gateway-error")

    def refuse(self, status: int, reason: str, source_ip: str) -> Reply:
        """For the web front, when a request is wrong before it can be read."""
        return self._refuse(_Exchange(source_ip, self._clock()), status, reason)

    # Steps 1 to 3: before the model sees anything.

    def _admit(self, ex: _Exchange, authorization: list[str], body: bytes) -> dict[str, Any]:
        ex.identity = self._authenticate(authorization)
        if not self._meter.request(ex.identity.key):
            raise Refusal(429, "request-limit")
        if len(body) > self.limits.max_body_bytes:
            raise Refusal(413, "body-too-large")
        request = parse_request(body, self.limits, self._models, self._policy.tool_scopes)
        ex.model = request["model"]
        if request.get("tool_choice") != "none":
            ex.offered = frozenset(t["function"]["name"] for t in request.get("tools", []))
        ex.signals, ex.signals_in_history = _find_signals(request["messages"])
        return map_text(request, lambda text: self._redact(ex, self._remove_unseen(ex, text)))

    def _authenticate(self, authorization: list[str]) -> Identity:
        if len(authorization) == 1 and authorization[0].startswith("Bearer "):
            identity = self._identities.get(_digest(authorization[0].removeprefix("Bearer ")))
            if identity is not None:
                return identity
        raise Refusal(401, "unauthenticated")

    @staticmethod
    def _redact(ex: _Exchange, text: str) -> str:
        cleaned, found = redact(text)
        ex.redactions += found
        return cleaned

    # Step 4: the model. The log line comes first, so a prompt that was sent is
    # always a prompt that was logged.

    def _ask(self, ex: _Exchange, request: dict[str, Any]) -> dict[str, Any]:
        payload = request_bytes(request)
        ex.prompt_tokens = estimate_tokens(payload)
        most = ex.prompt_tokens + request["max_tokens"]
        reserved = self._meter.reserve_tokens(ex.identity.key, most)
        if reserved is None:
            raise Refusal(429, "token-limit")
        self._log_request(ex, None, None)
        ex.accepted, ex.redactions, ex.tokens_counted = True, Counter(), most
        try:
            raw = self._model(payload)
            answer = parse_answer(raw)
        except Exception:  # the reservation stays: the work may have been done
            raise Refusal(502, "model-error") from None
        # The larger of the two counts. A model server that reports nothing, or
        # too little, does not get anyone a free answer.
        written = estimate_tokens(dump([answer["content"], answer["tool_calls"]]).encode())
        ex.tokens_counted = max(ex.prompt_tokens, answer["prompt_tokens"]) + max(
            written, answer["completion_tokens"]
        )
        self._meter.settle_tokens(reserved, ex.tokens_counted)
        return answer

    # Steps 5 and 6: nothing below trusts the answer.

    def _check_answer(self, ex: _Exchange, answer: dict[str, Any]) -> Reply:
        content = answer["content"]
        if content is not None:
            content = self._clean_answer_text(ex, content)
        kept, denied = [], []
        for proposed in answer["tool_calls"]:
            call, rule = self._check_tool_call(ex, proposed)
            if rule == "allowed":
                kept.append({
                    "id": f"call_{len(kept)}_{ex.request_id}",
                    "type": "function",
                    "function": {"name": call.tool, "arguments": dump(call.arguments)},
                })
            else:
                denied.append({"tool": _tool_name(call), "rule": rule})
                if rule == "unconfirmed-irreversible-action":
                    # Every other rule passed. The approval page needs to show
                    # a person exactly what they are approving.
                    denied[-1]["arguments"] = call.arguments
        message: dict[str, Any] = {"role": "assistant", "content": content}
        if kept:
            message["tool_calls"] = kept
        finish = "tool_calls" if kept else "length" if answer["cut_short"] else "stop"
        return Reply(200, dump({
            "id": ex.request_id,
            "object": "chat.completion",
            "created": int(time.time()),
            "model": ex.model,
            "choices": [{"index": 0, "message": message, "finish_reason": finish}],
            "gateway": {"denied_tool_calls": denied, "links_removed": ex.links_removed},
        }).encode())

    def _clean_answer_text(self, ex: _Exchange, text: str) -> str:
        """Links go first, and again last: folding look-alike characters during
        redaction can turn something that was not a link into one."""
        text, before = remove_links(self._remove_unseen(ex, text), self._link_hosts)
        text, after = remove_links(self._redact(ex, text), self._link_hosts)
        ex.links_removed += before + after
        return text

    @staticmethod
    def _remove_unseen(ex: _Exchange, text: str) -> str:
        cleaned, found = remove_unseen(text)
        ex.redactions += Counter({UNSEEN: found})
        return cleaned

    def _check_tool_call(self, ex: _Exchange, proposed: Any) -> tuple[ToolCall | None, str]:
        """Decide one proposed call and log it. The call returned is the one that
        was checked: its arguments were read, redacted, and then authorized."""
        before = ex.redactions.copy()
        call = _read_call(proposed)
        if call is None:
            rule = "unreadable-call"
        elif not self._meter.tool_call(ex.identity.key):
            rule = "tool-call-limit"
        else:
            call, rule = self._redact_and_authorize(ex, call)
        allowed = rule == "allowed"
        ex.allowed += allowed
        ex.denied += not allowed
        self._log.write({
            **self._common(ex, "tool_call"),
            "decision": "allow" if allowed else "deny",
            "tool": _tool_name(call),
            "rule": rule,
            "redactions": dict(ex.redactions - before),
        })
        return call, rule

    def _redact_and_authorize(self, ex: _Exchange, call: ToolCall) -> tuple[ToolCall, str]:
        try:
            arguments = map_text(
                call.arguments, lambda text: self._redact(ex, self._remove_unseen(ex, text))
            )
        except Refusal:  # something that had to be removed, used as an argument's name
            return call, "unreadable-call"
        call = replace(call, arguments=arguments)
        if call.tool in self._policy.tool_scopes and call.tool not in ex.offered:
            return call, "tool-not-offered"
        return call, self._authorize(ex.identity, call)

    def _authorize(self, identity: Identity, call: ToolCall) -> str:
        token = confirmation_token_for(_session(identity), call)
        if self.approvals.held(token):
            session = _session(identity, frozenset({token}))
            call = replace(call, confirmation_token=token)
        else:
            session = _session(identity)
        decision = authorize(session, call, self._policy)
        if not decision.allowed:
            return decision.rule
        if call.tool in self._policy.irreversible and not self.approvals.spend(token):
            return "unconfirmed-irreversible-action"
        return "allowed"

    # Step 7: the log.

    def _common(self, ex: _Exchange, event: str) -> dict[str, Any]:
        now = datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")
        return {
            "schema": SCHEMA,
            "time": now,
            "event": event,
            "request_id": ex.request_id,
            "source_ip": ex.source_ip,
            "subject": ex.identity.subject if ex.identity else None,
            "tenant": ex.identity.tenant if ex.identity else None,
        }

    def _log_request(self, ex: _Exchange, status: int | None, reason: str | None) -> None:
        self._log.write({
            **self._common(ex, "request"),
            "decision": "allow" if reason is None else "deny",
            "reason": reason,
            "status": status,
            "model": ex.model,
            "prompt_tokens_estimate": ex.prompt_tokens,
            "redactions": dict(ex.redactions),
            "signals": sorted(ex.signals),
            "signals_in_history": sorted(ex.signals_in_history),
        })

    def _log_response(self, ex: _Exchange, status: int, reason: str | None) -> None:
        self._log.write({
            **self._common(ex, "response"),
            "decision": "allow" if reason is None else "deny",
            "reason": reason,
            "status": status,
            "model": ex.model,
            "tokens_counted": ex.tokens_counted,
            "redactions": dict(ex.redactions),
            "links_removed": ex.links_removed,
            "tool_calls_allowed": ex.allowed,
            "tool_calls_denied": ex.denied,
            "duration_ms": max(0, round((self._clock() - ex.started) * 1000)),
        })

    def _refuse(self, ex: _Exchange, status: int, reason: str) -> Reply:
        """Log the refusal and answer with its reason. The reason is a fixed
        word: no detail of the error, the model server or the policy."""
        try:
            (self._log_response if ex.accepted else self._log_request)(ex, status, reason)
        except Exception:  # still a refusal. A broken log must never become a yes
            status, reason = 503, "gateway-error"
        error = {"type": reason, "request_id": ex.request_id}
        return Reply(status, dump({"error": error}).encode())


def _find_signals(messages: list[dict[str, Any]]) -> tuple[set[str], set[str]]:
    """Signals in the new text, and in the text from earlier turns.

    An app sends the whole conversation every time. One odd message would be
    seen again on each later turn and look like a user who keeps trying. New
    means after the model's last message.
    """
    roles = [m["role"] for m in messages]
    turn = len(roles) - roles[::-1].index("assistant") if "assistant" in roles else 0

    def found(part: list[dict[str, Any]]) -> set[str]:
        return {
            f"{m['role']}:{name}"
            for m in part if m["role"] in ("user", "tool") for name in signals(m["content"])
        }

    return found(messages[turn:]), found(messages[:turn])


def _digest(token: str) -> str:
    """The gateway keeps this and not the token. A token is long and random, so
    a plain hash is enough. A password would need a slow one."""
    return hashlib.sha256(token.encode("utf-8", "surrogateescape")).hexdigest()


def _read_call(proposed: Any) -> ToolCall | None:
    """The call the model wrote, or None if it cannot be read one way only."""
    function = proposed.get("function") if isinstance(proposed, dict) else None
    if not isinstance(function, dict) or not isinstance(function.get("name"), str):
        return None
    try:
        arguments = strict_loads(function.get("arguments") or "")
    except (ValueError, TypeError, AttributeError):
        return None
    return ToolCall(function["name"], arguments) if isinstance(arguments, dict) else None


def _tool_name(call: ToolCall | None) -> str:
    """A name safe to log and return. The model chose it, so it may be anything."""
    if call is None:
        return "unreadable"
    ordinary = is_name(call.tool) and not redact(call.tool)[1]
    return call.tool if ordinary else "not-a-plain-name"
