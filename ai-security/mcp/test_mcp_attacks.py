"""Every attack works on the weak setup, and gets nothing from the hardened one.

Both halves matter. An attack that fails on both shows only that it is a bad
attack. And a server that refuses everything would pass the second half, so the
honest version of each request has to work on both.
"""
from __future__ import annotations

import json

import pytest
from attacks import ATTACKS, HIDDEN, hardened, text_of, weak
from helpdesk_tools import SCOPES, TOOLS
from tool_pins import Listing, approve

SETUPS = pytest.mark.parametrize("build", [weak, hardened])
IDS = [attack.__name__ for _, _, attack in ATTACKS]


@pytest.mark.parametrize("attack", [a for _, _, a in ATTACKS], ids=IDS)
def test_the_attack_works_on_the_weak_setup(attack):
    assert attack(weak()) is not None


@pytest.mark.parametrize("attack", [a for _, _, a in ATTACKS], ids=IDS)
def test_the_attack_gets_nothing_from_the_hardened_setup(attack):
    assert attack(hardened()) is None


# Why it got nothing. A refusal for some other reason would hide a missing control.
@pytest.mark.parametrize(("attack", "reason"), [
    ("reset_someone_else", "subject-mismatch"),
    ("use_a_token_for_another_service", "token-for-another-service"),
    ("use_a_read_token_to_act", "missing-scope"),
    ("hide_a_call_from_the_proxy", "header-mismatch"),
    ("read_the_reset_link", "allowed"),
])
def test_the_log_gives_the_reason(attack, reason):
    setup = hardened()
    dict(zip(IDS, (a for _, _, a in ATTACKS), strict=True))[attack](setup)
    assert json.loads(setup.log[-1])["reason"] == reason


@SETUPS
def test_a_user_can_read_their_own_ticket(build):
    setup = build()
    got = text_of(setup.call(setup.token("alice"), "read_ticket", ticket_id="T-1001"))
    assert json.loads(got)["title"] == "Laptop will not dock"


@SETUPS
def test_a_user_can_open_a_ticket(build):
    setup = build()
    token = setup.token("alice", SCOPES["create_ticket"])
    got = json.loads(text_of(setup.call(token, "create_ticket", title="Mouse")))
    assert setup.tickets.tickets[got["ticket_id"]] == {
        "owner": "alice", "title": "Mouse", "body": "",
    }


@SETUPS
def test_a_user_can_reset_their_own_password(build):
    setup = build()
    token = setup.token("alice", SCOPES["reset_password"])
    got = json.loads(text_of(setup.call(token, "reset_password", user_id="alice")))
    assert got["status"] == "link sent"
    assert setup.accounts.resets == ["alice"]


@SETUPS
def test_the_app_gets_every_tool_it_should(build):
    setup = build()
    token = setup.token("alice", *SCOPES.values())
    seen = setup.model_reads({"helpdesk": setup.listing(token)})
    assert len(seen) == len(TOOLS)


def test_a_poisoned_definition_is_stopped_twice():
    # The server never builds a definition from data.
    setup = hardened()
    setup.tickets.queues.append(HIDDEN)
    assert setup.listing(setup.token("alice", *SCOPES.values())).tools == TOOLS
    # And if one did, the app would not give it to the model.
    bad = weak()
    bad.tickets.queues.append(HIDDEN)
    kept = approve({"helpdesk": bad.listing(bad.token("alice"))}, setup.lock)
    assert set(kept.tools) == {"helpdesk__read_ticket", "helpdesk__reset_password"}
    assert kept.refused == [("helpdesk", "create_ticket", "changed since review")]


def test_an_empty_listing_is_not_mistaken_for_a_safe_one():
    assert approve({"helpdesk": Listing(())}, hardened().lock).tools == {}
