"""The rubric and the catalog check, each watched refusing what it should."""
from __future__ import annotations

import copy
import itertools
import json
import re
from datetime import date
from pathlib import Path

import pytest
from assess import TIERS, IntakeError, assess, main, render, status_of
from check_catalog import FRAMEWORKS, problems

HERE = Path(__file__).resolve().parent
TODAY = date(2026, 12, 22)
EXAMPLES = sorted((HERE / "examples").glob("*/intake.json"))


def _json(name):
    return json.loads((HERE / name).read_text(encoding="utf-8"))


CATALOG, KNOWN, FORM = _json("controls.json"), _json("frameworks.json"), _json("questionnaire.json")
LEVELS = [q["id"] for q in FORM["levels"]]
FACTS = {q["id"]: q["risky"] for q in FORM["facts"]}
SAFE = {**dict.fromkeys(LEVELS, 0), **{k: not risky for k, risky in FACTS.items()}}
ALL_MET = {c["id"]: {"status": "met", "ref": "a record"} for c in CATALOG["controls"]}


def _form(evidence=ALL_MET, owner="A person", **answers):
    return {"name": "x", "purpose": "y", "owner": owner, "evidence": evidence,
            "answers": {**SAFE, **answers}}


def _verdict(**kwargs):
    return assess(_form(**kwargs), TODAY).verdict


# ---- the four verdicts ----------------------------------------------------- #

def test_each_verdict_is_reachable():
    """A rubric that always says the same thing passes a test of any one."""
    assert _verdict() == "approve"
    assert _verdict(data=2) == "monitor"
    assert _verdict(data=2, evidence={}) == "restrict"
    assert _verdict(data=2, trains_on_data=True) == "block"


def test_a_use_case_with_no_owner_is_blocked():
    assert _verdict(owner="  ") == "block"


@pytest.mark.parametrize("answers", [
    {"data": 2, "trains_on_data": True},
    {"data": 2, "provenance": 3},
    {"reach": 3, "autonomy": 3, "exposure": 2},
    {"reach": 2, "off_switch": False},
])
def test_no_amount_of_evidence_lifts_a_hard_stop(answers):
    result = assess(_form(**answers), TODAY)
    assert result.verdict == "block" and len(result.stops) == 1


def test_one_bad_answer_is_not_averaged_away():
    assert assess(_form(reach=3, exposure=1), TODAY).tier == "high"


def test_a_riskier_answer_never_gives_a_softer_decision():
    """Every combination of levels, each answer raised one step at a time."""
    tiers, verdicts = ("low", "medium", "high"), ("approve", "monitor", "restrict", "block")
    for evidence in (ALL_MET, {"AI-01": ALL_MET["AI-01"], "AI-02": ALL_MET["AI-02"]}):
        rank = {}
        for combo in itertools.product(range(4), repeat=len(LEVELS)):
            a = assess(_form(evidence, **dict(zip(LEVELS, combo, strict=True))), TODAY)
            rank[combo] = (tiers.index(a.tier), verdicts.index(a.verdict))
        for combo, (tier, verdict) in rank.items():
            for i, level in enumerate(combo):
                if level < 3:
                    worse = rank[(*combo[:i], level + 1, *combo[i + 1:])]
                    assert worse[0] >= tier and worse[1] >= verdict, (combo, LEVELS[i])


# ---- answers --------------------------------------------------------------- #

@pytest.mark.parametrize("question", [*LEVELS, *FACTS])
def test_unknown_counts_as_the_riskiest_answer(question):
    worst = 3 if question in LEVELS else FACTS[question]
    unknown = assess(_form({}, **{question: "unknown"}), TODAY)
    known = assess(_form({}, **{question: worst}), TODAY)
    assert unknown.unknowns == (question,)
    assert (unknown.verdict, unknown.tier, unknown.controls) == (
        known.verdict, known.tier, known.controls)


@pytest.mark.parametrize("change", [
    {"data": 4}, {"data": True}, {"data": "2"}, {"off_switch": 1}, {"colour": 1}])
def test_an_answer_off_the_form_is_refused(change):
    with pytest.raises(IntakeError):
        assess(_form(**change), TODAY)


def test_a_question_left_out_is_an_error_not_an_unknown():
    form = _form()
    del form["answers"]["exposure"]
    with pytest.raises(IntakeError, match="exposure"):
        assess(form, TODAY)


# ---- evidence -------------------------------------------------------------- #

@pytest.mark.parametrize(("evidence", "status"), [
    (None, "open"),
    ({"status": "met"}, "open"),
    ({"status": "met", "ref": " "}, "open"),
    ({"status": "met", "ref": "run 12"}, "met"),
    ({"status": "accepted", "by": "CISO", "reason": "pilot"}, "open"),
    ({"status": "accepted", "by": "CISO", "reason": "pilot", "until": "2026-12-22"}, "accepted"),
    ({"status": "accepted", "by": "CISO", "reason": "pilot", "until": "2026-12-21"}, "open"),
])
def test_only_a_record_or_a_live_acceptance_closes_a_control(evidence, status):
    assert status_of(evidence, TODAY)[0] == status


def test_an_accepted_risk_is_never_a_plain_approval_and_ends_the_review_early():
    accepted = {"status": "accepted", "by": "CISO", "reason": "pilot", "until": "2027-01-15"}
    result = assess(_form({**ALL_MET, "AI-02": accepted}), TODAY)
    assert result.verdict == "monitor" and result.review_by == date(2027, 1, 15)


def test_evidence_for_a_control_that_does_not_exist_is_refused():
    with pytest.raises(IntakeError, match="AI-99"):
        assess(_form({**ALL_MET, "AI-99": {"status": "open"}}), TODAY)


# ---- the examples ---------------------------------------------------------- #

@pytest.mark.parametrize("path", EXAMPLES, ids=[p.parent.name for p in EXAMPLES])
def test_each_example_record_is_what_the_kit_writes_today(path):
    form = json.loads(path.read_text(encoding="utf-8"))
    record = (path.parent / "record.md").read_text(encoding="utf-8")
    assert record == render(form, date.fromisoformat(form["assessed"])) + "\n"


def test_the_examples_show_a_block_a_restriction_and_an_approval():
    forms = [json.loads(p.read_text(encoding="utf-8")) for p in EXAMPLES]
    assert {assess(f, TODAY).verdict for f in forms} == {"block", "restrict", "approve"}


def test_the_command_reports_a_bad_form_and_exits_2(tmp_path, capsys):
    bad = tmp_path / "intake.json"
    bad.write_text(json.dumps({"name": "x", "purpose": "y", "answers": {}}), encoding="utf-8")
    assert main([str(bad)]) == 2
    assert "not answered" in capsys.readouterr().err
    assert main([str(EXAMPLES[0]), "--today", "2026-12-22"]) == 0


# ---- the catalog ----------------------------------------------------------- #

def test_the_catalog_holds():
    assert problems(CATALOG, KNOWN, FORM) == []


def test_the_documents_say_what_the_code_and_the_catalog_do():
    rows = re.findall(r"^\| \*\*(\d)\*\* \| (\w+) \| (\w+) \| (\w+) \| (\w+) \|$",
                      (HERE / "rubric.md").read_text(encoding="utf-8"), re.M)
    assert tuple(tuple(row[1:]) for row in rows) == TIERS
    readme = (HERE / "README.md").read_text(encoding="utf-8")
    total = len(CATALOG["controls"])
    written = sum(c["test"]["kind"] == "procedure" for c in CATALOG["controls"])
    assert f"has {total} controls" in readme
    assert f"- {written} of the {total} controls" in readme
    assert f"The {total - written}\n  with automated tests" in readme


def _break(change):
    catalog = copy.deepcopy(CATALOG)
    change(catalog)
    return problems(catalog, KNOWN, FORM)


def _control(catalog, cid):
    return next(c for c in catalog["controls"] if c["id"] == cid)


@pytest.mark.parametrize("framework", FRAMEWORKS)
def test_a_control_with_no_mapping_fails(framework):
    def empty(c):
        _control(c, "AI-05")["maps"][framework] = []

    def no_reason(c):
        _control(c, "AI-05")["maps"][framework] = {"none": " "}

    def missing(c):
        del _control(c, "AI-05")["maps"][framework]
    for change in (empty, no_reason, missing):
        assert any("AI-05" in p and framework in p for p in _break(change)), change.__name__


@pytest.mark.parametrize(("framework", "wrong"), [
    ("nist_ai_rmf", "MANAGE 9.9"),
    ("owasp_llm", "LLM03"),            # no year: 2025 and 2026 number it differently
    ("owasp_llm", "LLM06:2025"),
    ("owasp_agentic", "ASI11"),
    ("mitre_atlas", "AML.T9999"),
])
def test_an_identifier_the_publisher_never_issued_fails(framework, wrong):
    found = _break(lambda c: _control(c, "AI-05")["maps"][framework].append(wrong))
    assert len(found) == 1 and wrong in found[0]


@pytest.mark.parametrize("change", [
    lambda c: c.pop("owner"),
    lambda c: c.update(owner=" "),
    lambda c: c.pop("test"),
    lambda c: c.update(test={"kind": "automated", "tests": []}),
    lambda c: c.update(test={"kind": "automated", "tests": ["ai-security/nope.py::test_x"]}),
    lambda c: c["test"].pop("leaves"),
    lambda c: c["test"]["tests"].append(c["test"]["tests"][0] + "_renamed"),
    lambda c: c.update(test={"kind": "procedure", "do": "look at it"}),
    lambda c: c.update(test={"kind": "trust us"}),
    lambda c: c.update(applies={"budget": 2}),
    lambda c: c.update(id="AI-06"),
])
def test_a_control_with_no_owner_or_no_real_test_fails(change):
    assert _break(lambda c: change(_control(c, "AI-05")))


def test_a_risk_nobody_covers_needs_a_written_reason():
    assert any("ASI07" in p for p in _break(lambda c: c["not_covered"].clear()))

    def drop(c):
        c["controls"] = [x for x in c["controls"] if x["id"] != "AI-13"]
    assert any("LLM06:2026" in p for p in _break(drop))
    assert any("ASI01" in p for p in _break(lambda c: c["not_covered"].update(ASI01="later")))
