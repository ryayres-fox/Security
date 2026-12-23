"""What can be checked without a query engine: the logs, the columns, the pages.

`test_rules.py` runs the rules themselves.
"""
from __future__ import annotations

import re
from pathlib import Path

import make_logs
import pytest
import run_rules
from audit_log import FIELDS

HERE = Path(__file__).parent
SECTIONS = ["What fired", "Be ready", "Detect", "Respond", "Recover", "Improve"]


@pytest.mark.parametrize("name", make_logs.SCENARIOS)
def test_the_saved_logs_are_what_the_gateway_writes(name):
    """If this fails, the gateway's log changed. Run make_logs.py, then check
    that every rule still finds what it should."""
    saved = (make_logs.LOGS / f"{name}.jsonl").read_text(encoding="utf-8")
    assert saved == make_logs.build(name)


def test_every_log_file_belongs_to_a_scenario():
    assert {p.stem for p in make_logs.LOGS.glob("*")} == set(make_logs.SCENARIOS)


def test_the_columns_are_the_gateways_fields():
    fields = {name for event in FIELDS.values() for name in event}
    assert {"time", *run_rules.COLUMNS} - {"TimeGenerated"} == fields


def test_the_column_names_are_ones_log_analytics_accepts():
    """Its rules, read on 23 December 2026: letters, digits and underscores, 2 to
    45 characters, and not a name it keeps for itself."""
    reserved = {"id", "billedsize", "isbillable", "invalidtimegenerated", "tenantid", "title",
                "type", "uniqueid"}
    for name in run_rules.COLUMNS:
        assert re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{1,44}", name) and name.lower() not in reserved


@pytest.mark.parametrize("rule", make_logs.RULES)
def test_every_rule_has_its_parts(rule):
    assert (HERE / "rules" / f"{rule}.sigma.yml").exists()
    assert (HERE / "rules" / f"{rule}.sentinel.yaml").exists()
    assert make_logs.SCENARIOS[f"{rule}.fires"][1][rule]
    assert rule not in make_logs.SCENARIOS[f"{rule}.quiet"][1]


@pytest.mark.parametrize("rule", make_logs.RULES)
def test_every_rule_has_a_one_page_playbook(rule):
    text = (HERE / "playbooks" / f"{rule}.md").read_text(encoding="utf-8")
    assert re.findall(r"^## (.+)$", text, re.M) == SECTIONS
    assert len(text.split()) <= 450
    for section in re.split(r"^## .+$", text, flags=re.M)[1:]:
        assert section.strip()


def test_no_rule_or_playbook_is_left_over():
    rules = {p.name.split(".")[0] for p in (HERE / "rules").iterdir()}
    pages = {p.stem for p in (HERE / "playbooks").iterdir()}
    assert rules == pages == set(make_logs.RULES)
