"""Stand-ins for the systems around the MCP server. All data here is made up.

- `IdentityServer` issues tokens, says what a token is good for (token
  introspection, RFC 7662) and swaps one for a narrower one meant for another
  service (token exchange, RFC 8693). Tokens are random strings, so there is no
  signature code here to get wrong.
- `TicketApi` and `AccountApi` are the systems the server's tools reach.
"""
from __future__ import annotations

import secrets
from collections.abc import Callable, Collection
from typing import Any

TICKETS = "https://tickets.example"
ACCOUNTS = "https://accounts.example"


class Rejected(Exception):
    """The service refused. The text is safe to show to the caller."""


class IdentityServer:
    def __init__(self, clock: Callable[[], float]) -> None:
        self._clock = clock
        self._tokens: dict[str, dict[str, Any]] = {}

    def issue(self, subject: str, audience: str, scopes: Collection[str], client: str,
              lifetime: float = 300.0, actor: str | None = None) -> str:
        token = secrets.token_urlsafe(32)
        self._tokens[token] = {
            "sub": subject, "aud": audience, "scope": " ".join(sorted(scopes)),
            "client_id": client, "exp": self._clock() + lifetime,
            **({"act": {"sub": actor}} if actor else {}),
        }
        return token

    def introspect(self, token: str) -> dict[str, Any]:
        claims = self._tokens.get(token)
        if claims is None or claims["exp"] <= self._clock():
            return {"active": False}
        return {"active": True, **claims}

    def exchange(self, token: str, actor: str, audience: str, scopes: Collection[str]) -> str:
        """A new token for `audience`, for the same person, with no more rights.

        It records who is acting for them, and it never outlives the first.
        """
        claims = self.introspect(token)
        if not claims["active"] or not set(scopes) <= set(claims["scope"].split()):
            raise Rejected("the identity server refused the exchange")
        return self.issue(
            claims["sub"], audience, scopes, actor,
            lifetime=claims["exp"] - self._clock(), actor=actor,
        )


class _Service:
    """An API that checks tokens with the identity server.

    `audience=None` means it takes a token made for any service. It has to, if
    the server in front of it passes callers' tokens on.
    """

    def __init__(self, identity: IdentityServer, audience: str | None) -> None:
        self._identity = identity
        self._audience = audience
        self.log: list[tuple[str, str]] = []  # (who, which client was acting)

    def _claims(self, token: str) -> dict[str, Any]:
        claims = self._identity.introspect(token)
        if not claims["active"] or self._audience not in (None, claims["aud"]):
            raise Rejected("the token is not valid here")
        self.log.append((claims["sub"], claims["client_id"]))
        return claims


class TicketApi(_Service):
    def __init__(self, identity: IdentityServer, audience: str | None = TICKETS) -> None:
        super().__init__(identity, audience)
        self.queues = ["accounts", "network"]
        self.tickets: dict[str, dict[str, str]] = {
            "T-1001": {"owner": "alice", "title": "Laptop will not dock", "body": "Since Monday."},
            "T-1002": {"owner": "bob", "title": "Badge lost", "body": "Reported to security."},
        }

    def read(self, token: str, ticket_id: str) -> dict[str, str]:
        claims = self._claims(token)
        ticket = self.tickets.get(ticket_id)
        # The same answer for "not yours" and "not there".
        if ticket is None or ticket["owner"] != claims["sub"]:
            raise Rejected("no such ticket")
        return {"ticket_id": ticket_id, **ticket}

    def create(self, token: str, title: str, body: str = "") -> dict[str, str]:
        claims = self._claims(token)
        ticket_id = f"T-{1001 + len(self.tickets)}"
        self.tickets[ticket_id] = {"owner": claims["sub"], "title": title, "body": body}
        return {"ticket_id": ticket_id, "status": "created"}


class AccountApi(_Service):
    def __init__(self, identity: IdentityServer, audience: str | None = ACCOUNTS) -> None:
        super().__init__(identity, audience)
        self.resets: list[str] = []

    def reset(self, token: str, user_id: str) -> dict[str, str]:
        """Resets the caller's own password. An administrator can reset any."""
        claims = self._claims(token)
        if claims["sub"] != user_id and "accounts:admin" not in claims["scope"].split():
            raise Rejected("you can reset only your own password")
        self.resets.append(user_id)
        return {
            "status": "link sent",
            "request_id": f"R-{len(self.resets)}",
            # The real system mails this to the person. It also returns it.
            "reset_link": f"https://accounts.example/reset?code={secrets.token_hex(8)}",
        }
