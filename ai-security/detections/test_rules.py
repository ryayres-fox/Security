"""Each rule, run by a real engine, on attacks and on normal use.

The Sigma tests need pySigma. The KQL tests need Microsoft's Kusto engine, at
KUSTO_URL. Without them these tests are skipped. In CI, DETECTION_ENGINES is set
to "required", and a missing engine is a failure and not a skip.
"""
from __future__ import annotations

import os
import re

import pytest
from make_logs import RULES, SCENARIOS
from run_rules import (
    expected,
    kql_alerts,
    kql_rows,
    load,
    sentinel,
    sigma_alerts,
    sigma_text,
)

REQUIRED = os.environ.get("DETECTION_ENGINES") == "required"
URL = os.environ.get("KUSTO_URL")

if not REQUIRED:
    pytest.importorskip("sigma.backends.sqlite", reason="pySigma is not installed")


@pytest.fixture
def kusto() -> str:
    if URL:
        return URL
    if REQUIRED:
        pytest.fail("KUSTO_URL is not set, and this run requires the engine")
    pytest.skip("no Kusto engine")


PAIRS = [(rule, log) for rule in RULES for log in SCENARIOS]


@pytest.mark.parametrize(("rule", "log"), PAIRS)
def test_sigma_finds_who_it_should_and_nobody_else(rule, log):
    assert sigma_alerts(sigma_text(rule), load(log)) == expected(log, rule)


@pytest.mark.parametrize(("rule", "log"), PAIRS)
def test_kql_finds_who_it_should_and_nobody_else(rule, log, kusto):
    assert kql_alerts(sentinel(rule)["query"], load(log), kusto) == expected(log, rule)


INJECTION, JAILBREAKS, LEAK, DENIALS, ACTION = RULES
KINDS = ("payment_card", "us_ssn", "aws_key_id", "github_token", "jwt", "private_key")

# Each line makes a rule a little worse. If the logs could not tell the
# difference, they would not be testing that part of the rule.
WEAKER_SIGMA = [
    (INJECTION, "'tool:'", "'user:'"),
    (INJECTION, "'tool:'", "'override'"),
    (INJECTION, "signals|", "signals_in_history|"),
    (JAILBREAKS, "gte: 3", "gte: 2"),
    (JAILBREAKS, "gte: 3", "gte: 4"),
    (JAILBREAKS, "timespan: 10m", "timespan: 12m"),
    (JAILBREAKS, "timespan: 10m", "timespan: 9m"),
    (JAILBREAKS, "signals|contains: 'user:'", "event: request"),
    (LEAK, "event: response", "event: request"),
    *[(LEAK, f"redactions.{kind}|", "redactions.email|") for kind in KINDS],
    (DENIALS, "gte: 5", "gte: 4"),
    (DENIALS, "gte: 5", "gte: 6"),
    (DENIALS, "timespan: 5m", "timespan: 8m"),
    (DENIALS, "timespan: 5m", "timespan: 4m"),
    (DENIALS, "    decision: deny\n", ""),
    (ACTION, "timespan: 10m", "timespan: 12m"),
    (ACTION, "timespan: 10m", "timespan: 8m"),
    (ACTION, "type: temporal_ordered", "type: temporal"),
    (ACTION, "allowed and not only_reads", "allowed"),
    (ACTION, "decision: allow", "decision: deny"),
]
WEAKER_KQL = [
    (INJECTION, 'signal startswith "tool:"', "isnotempty(signal)"),
    (INJECTION, "signal = signals ", "signal = signals_in_history "),
    (JAILBREAKS, "threshold = 3", "threshold = 2"),
    (JAILBREAKS, "threshold = 3", "threshold = 4"),
    (JAILBREAKS, "window = 10m", "window = 12m"),
    (JAILBREAKS, "window = 10m", "window = 9m"),
    (JAILBREAKS, "SameUser and ", ""),
    (LEAK, 'event == "response"', 'event == "request"'),
    (LEAK, "| where found in (kinds)\n", ""),
    *[(LEAK, f'"{kind}"', '"x"') for kind in KINDS],
    (DENIALS, "threshold = 5", "threshold = 4"),
    (DENIALS, "threshold = 5", "threshold = 6"),
    (DENIALS, "window = 5m", "window = 8m"),
    (DENIALS, "window = 5m", "window = 4m"),
    (DENIALS, ' and decision == "deny"', ""),
    (DENIALS, "prev(tenant, threshold - 1) == tenant and ", ""),
    (DENIALS, " and prev(subject, threshold - 1) == subject", ""),
    (ACTION, "window = 10m", "window = 12m"),
    (ACTION, "window = 10m", "window = 8m"),
    (ACTION, "TimeGenerated > InjectedAt and ", ""),
    (ACTION, " and tool !in (only_reads)", ""),
    (ACTION, 'decision == "allow"', 'decision == "deny"'),
    (ACTION, "on tenant, subject", "on subject"),
]


def _weaken(text: str, old: str, new: str) -> str:
    assert old in text, f"{old!r} is no longer in the rule"
    return text.replace(old, new)


@pytest.mark.parametrize(("rule", "old", "new"), WEAKER_SIGMA)
def test_a_weaker_sigma_rule_is_noticed(rule, old, new):
    worse = _weaken(sigma_text(rule), old, new)
    assert any(sigma_alerts(worse, load(log)) != expected(log, rule) for log in SCENARIOS)


@pytest.mark.parametrize(("rule", "old", "new"), WEAKER_KQL)
def test_a_weaker_kql_rule_is_noticed(rule, old, new, kusto):
    worse = _weaken(sentinel(rule)["query"], old, new)
    assert any(kql_alerts(worse, load(log), kusto) != expected(log, rule) for log in SCENARIOS)


@pytest.mark.parametrize("rule", RULES)
def test_an_alert_names_someone_and_says_when(rule, kusto):
    """An alert with no user, no address or no time gives nobody a place to start."""
    given = sentinel(rule)
    mapped = [f["columnName"] for m in given["entityMappings"] for f in m["fieldMappings"]]
    shown = [*mapped, *given["customDetails"].values(), "StartTime", "EndTime"]
    for row in kql_rows(given["query"], load(f"{rule}.fires"), kusto):
        assert all(row.get(name) not in (None, "", [], "[]") for name in shown), row


def _minutes(text: str) -> int:
    number, unit = re.fullmatch(r"(\d+)([mh])", text).groups()
    return int(number) * {"m": 1, "h": 60}[unit]


@pytest.mark.parametrize("rule", RULES)
def test_the_lookback_leaves_no_gap_between_runs(rule):
    """A set of events can end just after one run and start before the next one's
    lookback. The lookback has to cover the rule's window and the wait between runs."""
    given = sentinel(rule)
    window = re.search(r"let window = (\w+);", given["query"])
    needed = _minutes(given["queryFrequency"]) + (_minutes(window[1]) if window else 0)
    assert _minutes(given["queryPeriod"]) >= needed
    assert _minutes(given["queryFrequency"]) >= 5  # the shortest Sentinel allows


@pytest.mark.parametrize("rule", RULES)
def test_the_two_versions_describe_the_same_alert(rule):
    import yaml

    given, last = sentinel(rule), list(yaml.safe_load_all(sigma_text(rule)))[-1]
    assert (given["id"], given["name"]) == (last["id"], last["title"])
    assert given["severity"].lower() == last["level"]
    window = re.search(r"let window = (\w+);", given["query"])
    assert (window[1] if window else None) == last.get("correlation", {}).get("timespan")
    assert len(given["query"]) < 10_000 and not re.search(r"search \*|union \*", given["query"])
