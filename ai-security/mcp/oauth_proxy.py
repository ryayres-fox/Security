"""The confused deputy that the MCP specification describes, and its fix.

Some MCP servers stand in front of another company's API. That company knows the
server as one client, with one fixed id, and remembers that a person said yes to
it. So when a new program asks the MCP server for access, the other company sees
an id it knows and does not ask again. The person never approved the new program.

The fix is a question of the proxy's own: for each person and each program, asked
before anyone is sent on. `WeakProxy` skips it. `HardenedProxy` does not.

There is no network here. A browser is a set of cookies, and each step is a call.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from html import escape
from typing import Any
from urllib.parse import parse_qs, urlencode, urlsplit

PROXY_CLIENT_ID = "helpdesk-proxy"
CALLBACK = "https://helpdesk.example/callback"
UPSTREAM_SCOPES = "files.read"
STATE_SECONDS = 600


class Refused(Exception):
    pass


@dataclass
class Browser:
    """One person's browser: cookies, kept apart by site."""

    cookies: dict[str, dict[str, str]] = field(default_factory=dict)

    def at(self, site: str) -> dict[str, str]:
        return self.cookies.setdefault(site, {})


@dataclass(frozen=True)
class Page:
    html: str
    headers: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class Redirect:
    url: str

    def query(self, name: str) -> str:
        return parse_qs(urlsplit(self.url).query).get(name, [""])[0]


class OtherCompany:
    """The third party's login. It asks once for each client id, then remembers."""

    SITE = "login.other.example"

    def __init__(self) -> None:
        self._codes: dict[str, str] = {}
        self.times_asked = 0

    def authorize(self, browser: Browser, client_id: str, state: str) -> Redirect:
        cookies = browser.at(self.SITE)
        if cookies.get("consent") != client_id:
            self.times_asked += 1  # the person is shown a page, and says yes
            cookies["consent"] = client_id
        code = secrets.token_urlsafe(16)
        self._codes[code] = cookies["user"]
        return Redirect(f"{CALLBACK}?{urlencode({'code': code, 'state': state})}")

    def redeem(self, code: str) -> str:
        """The person this code is for."""
        if code not in self._codes:
            raise Refused("unknown code")
        return self._codes.pop(code)


@dataclass(frozen=True)
class Program:
    name: str
    redirect_uri: str


@dataclass(frozen=True)
class Asking:
    """What a program asked for, held until it is finished."""

    client_id: str
    redirect_uri: str
    client_state: str
    challenge: str
    user: str = ""
    expires: float = 0.0


def challenge_for(verifier: str) -> str:
    """PKCE, method S256 (RFC 7636)."""
    raw = hashlib.sha256(verifier.encode()).digest()
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


class _Proxy:
    SITE = "helpdesk.example"

    def __init__(self, upstream: OtherCompany, clock: Callable[[], float]) -> None:
        self._upstream = upstream
        self._clock = clock
        self._programs: dict[str, Program] = {}
        self._codes: dict[str, tuple[Asking, str]] = {}

    def register(self, name: str, redirect_uri: str) -> str:
        """Any program can register itself. That is the point of the attack."""
        client_id = "c-" + secrets.token_hex(8)
        self._programs[client_id] = Program(name, redirect_uri)
        return client_id

    def _hand_over(self, asking: Asking, user: str) -> Redirect:
        code = secrets.token_urlsafe(16)
        self._codes[code] = (asking, user)
        query = urlencode({"code": code, "state": asking.client_state})
        return Redirect(f"{asking.redirect_uri}?{query}")

    def redeem(self, client_id: str, code: str, verifier: str) -> str:
        """The person whose access this program now has."""
        asking, user = self._codes.pop(code, (None, ""))
        if asking is None or asking.client_id != client_id or not hmac.compare_digest(
            asking.challenge, challenge_for(verifier)
        ):
            raise Refused("this code is not yours")
        return user


class WeakProxy(_Proxy):
    """DELIBERATELY WEAK. Sends the person straight on, whoever is asking."""

    def __init__(self, upstream: OtherCompany, clock: Callable[[], float]) -> None:
        super().__init__(upstream, clock)
        self._waiting: dict[str, Asking] = {}

    def authorize(self, browser: Browser, client_id: str, redirect_uri: str,
                  client_state: str, challenge: str) -> Page | Redirect:
        state = secrets.token_urlsafe(16)
        self._waiting[state] = Asking(client_id, redirect_uri, client_state, challenge)
        return self._upstream.authorize(browser, PROXY_CLIENT_ID, state)

    def callback(self, browser: Browser, code: str, state: str) -> Redirect:
        return self._hand_over(self._waiting.pop(state), self._upstream.redeem(code))


class HardenedProxy(_Proxy):
    """Asks the person about this program, before the other company is involved."""

    def __init__(self, upstream: OtherCompany, clock: Callable[[], float]) -> None:
        super().__init__(upstream, clock)
        self._sessions: dict[str, str] = {}  # session cookie -> user
        self._agreed: set[tuple[str, str, str]] = set()
        self._forms: dict[tuple[str, str], Asking] = {}
        self._states: dict[tuple[str, str], Asking] = {}

    def sign_in(self, browser: Browser, user: str) -> None:
        session = secrets.token_urlsafe(32)
        self._sessions[session] = user
        browser.at(self.SITE)["__Host-session"] = session

    def _session(self, browser: Browser) -> tuple[str, str]:
        session = browser.at(self.SITE).get("__Host-session", "")
        if session not in self._sessions:
            raise Refused("sign in first")
        return session, self._sessions[session]

    def authorize(self, browser: Browser, client_id: str, redirect_uri: str,
                  client_state: str, challenge: str) -> Page | Redirect:
        session, user = self._session(browser)
        program = self._programs.get(client_id)
        if program is None or redirect_uri != program.redirect_uri:
            raise Refused("this address is not the one the program registered")
        asking = Asking(
            client_id, redirect_uri, client_state, challenge, user,
            self._clock() + STATE_SECONDS,
        )
        if (user, client_id, redirect_uri) in self._agreed:
            return self._send_on(browser, session, asking)
        form = secrets.token_urlsafe(32)
        self._forms[session, form] = asking
        return self._question(program, form)

    def answer(self, browser: Browser, form: Mapping[str, str]) -> Redirect:
        """The person pressed Allow, on our page, in their own session."""
        session, user = self._session(browser)
        asking = self._forms.pop((session, form.get("token", "")), None)
        if asking is None or asking.expires <= self._clock() or form.get("choice") != "allow":
            raise Refused("not approved")
        self._agreed.add((user, asking.client_id, asking.redirect_uri))
        return self._send_on(browser, session, asking)

    def callback(self, browser: Browser, code: str, state: str) -> Redirect:
        session, user = self._session(browser)
        asking = self._states.pop((session, state), None)
        if asking is None or asking.expires <= self._clock():
            raise Refused("this answer does not belong to a request from this browser")
        if self._upstream.redeem(code) != user:
            raise Refused("a different person signed in at the other company")
        return self._hand_over(asking, user)

    def _send_on(self, browser: Browser, session: str, asking: Asking) -> Redirect:
        # The state is made here, after a yes, and never before it.
        state = secrets.token_urlsafe(32)
        self._states[session, state] = asking
        return self._upstream.authorize(browser, PROXY_CLIENT_ID, state)

    def _question(self, program: Program, form: str) -> Page:
        # The program chose its own name. The address is what a person can judge.
        parts: dict[str, Any] = {
            "name": escape(ascii(program.name)[1:-1]),
            "where": escape(ascii(program.redirect_uri)[1:-1]),
        }
        html = (
            "<!doctype html><title>Allow access?</title>"
            f"<h1>Allow {parts['name']}?</h1>"
            f"<p>It is asking for: {UPSTREAM_SCOPES}</p>"
            f"<p>Access will be sent to: {parts['where']}</p>"
            '<form method="post" action="/answer">'
            f'<input type="hidden" name="token" value="{form}">'
            '<button name="choice" value="allow">Allow</button>'
            '<button name="choice" value="deny">Do not allow</button></form>'
        )
        return Page(html, (
            ("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'"),
            ("X-Frame-Options", "DENY"),
            ("Cache-Control", "no-store"),
        ))
