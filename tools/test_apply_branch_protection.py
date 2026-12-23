"""Tests for branch protection as code.

`--check` exists to notice a rule that was relaxed. So each rule in the policy is
relaxed here in turn, and the check has to report it.
"""
from __future__ import annotations

import copy
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

from apply_branch_protection import CHECKS, POLICY, drift

REPO = Path(__file__).resolve().parents[1]
MAIN = POLICY["main"]
SWITCHES = sorted(key for key, value in MAIN.items() if isinstance(value, bool))
REVIEWS = MAIN["required_pull_request_reviews"]


def live() -> dict:
    """The policy in the shape GitHub returns it."""
    rules = {key: {"enabled": MAIN[key]} for key in SWITCHES}
    rules["required_status_checks"] = copy.deepcopy(MAIN["required_status_checks"])
    rules["required_pull_request_reviews"] = dict(REVIEWS)
    return rules


def test_matching_rules_report_nothing():
    assert drift(live(), MAIN) == []


@pytest.mark.parametrize("key", SWITCHES)
def test_a_flipped_or_missing_switch_is_reported(key):
    flipped, missing = live(), live()
    flipped[key]["enabled"] = not MAIN[key]
    del missing[key]
    assert [key in line for line in drift(flipped, MAIN)] == [True]
    assert [key in line for line in drift(missing, MAIN)] == [True]


@pytest.mark.parametrize("name", CHECKS)
def test_a_check_that_is_no_longer_required_is_reported(name):
    rules = live()
    rules["required_status_checks"]["contexts"].remove(name)
    assert [name in line for line in drift(rules, MAIN)] == [True]


def test_checks_that_accept_a_stale_branch_are_reported():
    rules = live()
    rules["required_status_checks"]["strict"] = False
    assert drift(rules, MAIN) == ["strict is False, expected True"]


@pytest.mark.parametrize("key", sorted(REVIEWS))
def test_a_changed_review_rule_is_reported(key):
    rules = live()
    rules["required_pull_request_reviews"][key] = "changed"
    assert [key in line for line in drift(rules, MAIN)] == [True]


@pytest.mark.parametrize(
    "rules", [None, {}, {**live(), "required_pull_request_reviews": None}]
)
def test_rules_that_cannot_be_read_are_not_a_match(rules):
    assert drift(rules, MAIN)


def test_the_lock_is_stated():
    # GitHub reads a missing lock_branch as false, so leaving it out unlocks main.
    assert MAIN["lock_branch"] is True


def test_every_ci_job_is_a_required_check():
    text = (REPO / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    names = re.findall(r"^    name: (.+)$", text, re.MULTILINE)
    versions = re.search(r"python: \[(.+)\]", text)[1].replace('"', "").split(", ")
    expected = set()
    for name in names:
        if "matrix.python" in name:
            expected |= {name.replace("${{ matrix.python }}", v) for v in versions}
        else:
            expected.add(name)
    assert set(CHECKS) == expected
