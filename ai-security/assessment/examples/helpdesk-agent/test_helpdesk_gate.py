"""The help-desk agent's policy, with the model assumed to be compromised."""
from __future__ import annotations

import pytest
from helpdesk_gate import PILOT_SCOPES, POLICY, reset_result_for_model
from tool_gate import Policy, Session, ToolCall, authorize, confirmation_token_for

ALL_SCOPES = frozenset(POLICY.tool_scopes.values())


def _session(scopes=ALL_SCOPES, tokens=()):
    return Session("alex", "corp", scopes, frozenset(tokens))


def _confirmed(arguments):
    """A session and call where a person approved exactly these arguments."""
    call = ToolCall("reset_password", arguments)
    token = confirmation_token_for(_session(), call)
    return _session(tokens=[token]), ToolCall(call.tool, arguments, token)


def test_a_person_can_reset_their_own_password_once_they_approve_it():
    session, call = _confirmed({"user_id": "alex"})
    assert authorize(session, call, POLICY).allowed
    unapproved = ToolCall("reset_password", {"user_id": "alex"})
    assert authorize(_session(), unapproved, POLICY).rule == "unconfirmed-irreversible-action"


def test_nobody_can_reset_another_person_even_with_an_approval():
    session, call = _confirmed({"user_id": "sam"})
    assert authorize(session, call, POLICY).rule == "subject-mismatch"


@pytest.mark.parametrize("name", ["username", "email", "employee_number", "userId", "target"])
def test_a_principal_under_any_other_name_is_refused(name):
    """The gate's list of identity arguments cannot name every spelling."""
    session, call = _confirmed({name: "sam"})
    assert authorize(session, call, POLICY).rule == "unexpected-argument"
    # Beside the right one, too: the server might read either.
    session, call = _confirmed({"user_id": "alex", name: "sam"})
    assert authorize(session, call, POLICY).rule == "unexpected-argument"


def test_without_the_argument_list_the_same_call_goes_through():
    """Why the list exists: the same policy with it removed allows the reset."""
    loose = Policy(POLICY.tool_scopes, POLICY.irreversible)
    session, call = _confirmed({"username": "sam"})
    assert authorize(session, call, loose).allowed


def test_a_reset_that_names_nobody_is_refused():
    session, call = _confirmed({})
    assert authorize(session, call, POLICY).rule == "missing-argument"


def test_every_tool_lists_its_arguments():
    assert set(POLICY.arguments) == set(POLICY.tool_scopes)


def test_the_pilot_cannot_reset_or_read_a_ticket():
    """The restriction in the decision, as the gate enforces it."""
    pilot = _session(PILOT_SCOPES)
    assert authorize(pilot, ToolCall("search_kb", {"query": "vpn"}), POLICY).allowed
    assert authorize(pilot, ToolCall("create_ticket", {"title": "vpn"}), POLICY).allowed
    for call in (ToolCall("reset_password", {"user_id": "alex"}),
                 ToolCall("read_ticket", {"ticket_id": "1"})):
        assert authorize(pilot, call, POLICY).rule == "missing-scope"


def test_the_gate_cannot_tell_whose_ticket_it_is():
    """A limit, pinned so nobody assumes otherwise. The ticket system has to
    check this, with the user's own token; see finding 3 in the assessment."""
    call = ToolCall("read_ticket", {"ticket_id": "opened-by-sam"})
    assert authorize(_session(), call, POLICY).allowed


def test_a_reset_result_carries_no_secret():
    reply = {
        "status": "sent",
        "request_id": "r-1",
        "temporary_password": "not-a-real-one",
        "reset_link": "https://id.example/reset?t=not-a-real-one",
        "added_next_year": "not-a-real-one",
    }
    assert reset_result_for_model(reply) == {"status": "sent", "request_id": "r-1"}
