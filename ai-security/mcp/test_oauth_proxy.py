"""One question for each person and each program, asked before anyone is sent on."""
from __future__ import annotations

import re

import pytest
from oauth_proxy import (
    CALLBACK,
    Browser,
    HardenedProxy,
    OtherCompany,
    Page,
    Redirect,
    Refused,
    challenge_for,
)

HOME = "https://app.example/cb"


class Clock:
    now = 1_000.0

    def __call__(self) -> float:
        return self.now


class World:
    """Bob, his browser, and a program he is about to use."""

    def __init__(self):
        self.clock = Clock()
        self.upstream = OtherCompany()
        self.proxy = HardenedProxy(self.upstream, self.clock)
        self.bob = self.person("bob")
        self.app = self.proxy.register("Notes app", HOME)

    def person(self, name):
        browser = Browser()
        browser.at(OtherCompany.SITE)["user"] = name
        self.proxy.sign_in(browser, name)
        return browser

    def ask(self, browser=None, app=None, uri=HOME):
        return self.proxy.authorize(
            browser or self.bob, app or self.app, uri, "app-state", challenge_for("v")
        )


def form_token(page: Page) -> str:
    return re.search(r'name="token" value="([^"]+)"', page.html)[1]


def allow(world, page, browser=None):
    return world.proxy.answer(
        browser or world.bob, {"token": form_token(page), "choice": "allow"}
    )


@pytest.fixture
def world():
    return World()


def test_a_person_who_agrees_gets_through(world):
    step = allow(world, world.ask())
    assert step.url.startswith(CALLBACK)
    done = world.proxy.callback(world.bob, step.query("code"), step.query("state"))
    assert done.url.startswith(HOME + "?")
    assert done.query("state") == "app-state"
    assert world.proxy.redeem(world.app, done.query("code"), "v") == "bob"


def test_a_yes_is_remembered_for_that_program_and_person_only(world):
    allow(world, world.ask())
    assert isinstance(world.ask(), Redirect)
    other = world.proxy.register("Notes app", HOME)  # same name, same address
    assert isinstance(world.ask(app=other), Page)
    assert isinstance(world.ask(browser=world.person("carol")), Page)


def test_nobody_is_sent_on_before_a_yes(world):
    page = world.ask()
    assert world.upstream.times_asked == 0
    assert world.proxy._states == {}
    for form in ({"token": form_token(page), "choice": "deny"}, {"choice": "allow"}, {}):
        with pytest.raises(Refused):
            world.proxy.answer(world.bob, form)
    assert world.upstream.times_asked == 0


def test_another_site_cannot_press_allow(world):
    page = world.ask()
    with pytest.raises(Refused):  # carol's browser, bob's form
        allow(world, page, world.person("carol"))
    with pytest.raises(Refused):  # bob's browser, a token the attacker made up
        world.proxy.answer(world.bob, {"token": "guess", "choice": "allow"})


def test_a_form_works_once_and_not_for_long(world):
    page = world.ask()
    world.clock.now += 600
    with pytest.raises(Refused):
        allow(world, page)
    page = world.ask()
    allow(world, page)
    with pytest.raises(Refused):
        allow(world, page)


@pytest.mark.parametrize("uri", [
    "https://evil.example/cb", HOME + "/", HOME + "?x=1", "https://app.example/cb2",
    "https://APP.example/cb", "http://app.example/cb", "",
])
def test_the_address_must_be_exactly_the_registered_one(world, uri):
    with pytest.raises(Refused):
        world.ask(uri=uri)


def test_an_unknown_program_is_refused(world):
    with pytest.raises(Refused):
        world.ask(app="c-unknown")


def test_someone_not_signed_in_is_refused(world):
    with pytest.raises(Refused):
        world.ask(browser=Browser())


def test_a_state_belongs_to_one_browser_once_and_not_for_long(world):
    step = allow(world, world.ask())
    code, state = step.query("code"), step.query("state")
    with pytest.raises(Refused):
        world.proxy.callback(world.person("carol"), code, state)
    with pytest.raises(Refused):
        world.proxy.callback(world.bob, code, "guess")
    world.proxy.callback(world.bob, code, state)
    fresh = world.upstream.authorize(world.bob, "helpdesk-proxy", state).query("code")
    with pytest.raises(Refused):  # the code is good, so only the used state can stop it
        world.proxy.callback(world.bob, fresh, state)
    step = world.ask()
    world.clock.now += 600
    with pytest.raises(Refused):
        world.proxy.callback(world.bob, step.query("code"), step.query("state"))


def test_a_different_person_at_the_other_company_is_refused(world):
    world.bob.at(OtherCompany.SITE)["user"] = "carol"
    step = allow(world, world.ask())
    with pytest.raises(Refused):
        world.proxy.callback(world.bob, step.query("code"), step.query("state"))


def test_a_code_is_for_one_program_with_the_right_verifier_once(world):
    def code():
        step = allow(world, page) if isinstance(page := world.ask(), Page) else page
        return world.proxy.callback(
            world.bob, step.query("code"), step.query("state")
        ).query("code")

    other = world.proxy.register("Other", HOME)
    for client, verifier in ((other, "v"), (world.app, "wrong")):
        with pytest.raises(Refused):
            world.proxy.redeem(client, code(), verifier)
    last = code()
    world.proxy.redeem(world.app, last, "v")
    with pytest.raises(Refused):
        world.proxy.redeem(world.app, last, "v")


def test_the_page_shows_what_a_person_needs_and_runs_nothing(world):
    evil = world.proxy.register(
        '<script>x</script>Help\u202edesk', "https://evil.example/cb"
    )
    page = world.ask(app=evil, uri="https://evil.example/cb")
    assert "https://evil.example/cb" in page.html
    assert "files.read" in page.html
    assert "<script" not in page.html and "\u202e" not in page.html
    headers = dict(page.headers)
    assert "frame-ancestors 'none'" in headers["Content-Security-Policy"]
    assert headers["X-Frame-Options"] == "DENY"


def test_pkce_matches_the_example_in_rfc_7636():
    assert challenge_for("dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk") == (
        "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM"
    )
