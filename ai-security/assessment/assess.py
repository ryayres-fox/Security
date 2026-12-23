"""Turn an intake form into a decision: approve, monitor, restrict or block.

The rules are code so that two assessors with the same answers reach the same
decision, and so that a rule can be tested. Nothing here averages. An average
lets four safe answers hide one that should have stopped the project.

    cd ai-security/assessment && python assess.py examples/helpdesk-agent/intake.json
"""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
REVIEW_DAYS = {"low": 365, "medium": 180, "high": 90}

# Tier by impact (row) and openness (column), each 0 to 3.
# Impact is what it could damage: the worse of `data` and `reach`.
# Openness is how easily it could go wrong: the worst of `autonomy`,
# `exposure` and `provenance`.
TIERS = (
    ("low", "low", "low", "medium"),
    ("low", "low", "medium", "medium"),
    ("medium", "medium", "high", "high"),
    ("medium", "high", "high", "high"),
)


class IntakeError(ValueError):
    """The form cannot be assessed as written."""


@dataclass(frozen=True)
class Assessment:
    verdict: str
    tier: str
    stops: tuple[str, ...]
    controls: tuple[tuple[dict, str, str], ...]  # (control, status, detail)
    unknowns: tuple[str, ...]
    review_by: date


def _load(name: str) -> dict:
    return json.loads((HERE / name).read_text(encoding="utf-8"))


def read_answers(form: dict) -> tuple[dict, list[str]]:
    """Each answer as a number or a bool, and the ids answered "unknown".

    An unknown counts as the riskiest answer. A question left out is an error,
    not an unknown: nobody has said anything about it yet.
    """
    questions = _load("questionnaire.json")
    given, answers, unknowns = form.get("answers", {}), {}, []
    known = {q["id"] for q in questions["levels"] + questions["facts"]}
    if extra := set(given) - known:
        raise IntakeError(f"not questions on the form: {sorted(extra)}")
    if missing := known - set(given):
        raise IntakeError(f"not answered: {sorted(missing)}")
    for q in questions["levels"]:
        value = given[q["id"]]
        if value == "unknown":
            unknowns.append(q["id"])
            value = 3
        if type(value) is not int or not 0 <= value <= 3:
            raise IntakeError(f"{q['id']}: {value!r} is not 0 to 3 or \"unknown\"")
        answers[q["id"]] = value
    for q in questions["facts"]:
        value = given[q["id"]]
        if value == "unknown":
            unknowns.append(q["id"])
            value = q["risky"]
        if type(value) is not bool:
            raise IntakeError(f"{q['id']}: {value!r} is not true, false or \"unknown\"")
        answers[q["id"]] = value
    return answers, unknowns


def tier_for(answers: dict) -> str:
    impact = max(answers["data"], answers["reach"])
    openness = max(answers["autonomy"], answers["exposure"], answers["provenance"])
    return TIERS[impact][openness]


def hard_stops(answers: dict, owner: str) -> list[str]:
    """What no control makes acceptable. Each names what would lift it."""
    stops = []
    if not owner.strip():
        stops.append("Nobody is accountable for it. Name an owner.")
    if answers["data"] >= 2 and answers["trains_on_data"]:
        stops.append(
            "The vendor may train on confidential data. Get terms and a setting that forbid it."
        )
    if answers["data"] >= 2 and answers["provenance"] == 3:
        stops.append(
            "Confidential data would go to a service nobody can identify. Use a reviewed one."
        )
    if answers["reach"] == 3 and answers["autonomy"] == 3 and answers["exposure"] >= 2:
        stops.append(
            "Outsiders can steer it, and it acts on accounts, money or production with no "
            "person and no undo. Add an approval, or take the tool away."
        )
    if answers["reach"] >= 2 and not answers["off_switch"]:
        stops.append("It can change systems and nobody can turn it off. Build and test a way to.")
    return stops


def applies(control: dict, answers: dict) -> bool:
    return all(
        answers[k] is want if type(want) is bool else answers[k] >= want
        for k, want in control["applies"].items()
    )


def status_of(evidence: dict | None, today: date) -> tuple[str, str]:
    """met, accepted or open, and why. Only a named record counts as met."""
    if not evidence:
        return "open", "no evidence given"
    status = evidence.get("status")
    if status == "met":
        ref = str(evidence.get("ref", "")).strip()
        return ("met", ref) if ref else ("open", "marked met with no record to check")
    if status == "accepted":
        if not all(str(evidence.get(k, "")).strip() for k in ("by", "until", "reason")):
            return "open", "an acceptance needs a name, an end date and a reason"
        text = f"risk accepted by {evidence['by']} until {evidence['until']}: {evidence['reason']}"
        if date.fromisoformat(evidence["until"]) < today:
            return "open", "expired, " + text
        return "accepted", text
    if status == "open":
        return "open", str(evidence.get("note", "")).strip() or "open"
    raise IntakeError(f"evidence status {status!r} is not met, accepted or open")


def assess(form: dict, today: date) -> Assessment:
    answers, unknowns = read_answers(form)
    tier = tier_for(answers)
    stops = hard_stops(answers, str(form.get("owner", "")))
    catalog = _load("controls.json")["controls"]
    evidence = form.get("evidence", {})
    if extra := set(evidence) - {c["id"] for c in catalog}:
        raise IntakeError(f"evidence for controls not in the catalog: {sorted(extra)}")
    controls = tuple(
        (c, *status_of(evidence.get(c["id"]), today)) for c in catalog if applies(c, answers)
    )
    states = {status for _, status, _ in controls}
    if stops:
        verdict = "block"
    elif "open" in states:
        verdict = "restrict"
    elif tier != "low" or "accepted" in states:
        verdict = "monitor"
    else:
        verdict = "approve"
    ends = [
        date.fromisoformat(evidence[c["id"]]["until"]) for c, s, _ in controls if s == "accepted"
    ]
    review = min([today + timedelta(days=REVIEW_DAYS[tier]), *ends])
    return Assessment(verdict, tier, tuple(stops), controls, tuple(unknowns), review)


MEANS = {
    "approve": "It may run as described.",
    "monitor": "It may run as described. Every control below has evidence, and the review "
    "date is sooner.",
    "restrict": "It may run only with the parts that depend on an open control turned off. "
    "An open control that covers the whole system must be accepted in writing, with an end "
    "date, before any of it runs.",
    "block": "It may not run. Each reason says what would lift it.",
}


def _cell(text: object) -> str:
    return " ".join(str(text).split()).replace("|", "\\|")


def render(form: dict, today: date) -> str:
    """The decision record, as Markdown."""
    a = assess(form, today)
    out = [
        f"# Decision record: {form['name']}",
        "",
        f"**{a.verdict.upper()}** · {a.tier} risk · assessed {today} · review by {a.review_by}",
        "",
        f"{MEANS[a.verdict]}",
        "",
        f"Owner: {form.get('owner') or 'none named'}. Purpose: {form['purpose']}",
        "",
    ]
    if a.stops:
        out += ["## Why it is blocked", "", *(f"- {s}" for s in a.stops), ""]
    if a.unknowns:
        names = ", ".join(a.unknowns)
        out += [f"Answered \"unknown\", counted as the riskiest answer: {names}.", ""]
    still = [(c, d) for c, s, d in a.controls if s == "open"]
    if still:
        out += ["## Open controls", "", "| Control | Owner | What is missing |"]
        out += ["| --- | --- | --- |"]
        out += [f"| {c['id']} {c['name']} | {c['owner']} | {_cell(d)} |" for c, d in still]
        out += [""]
    closed = [(c, s, d) for c, s, d in a.controls if s != "open"]
    if closed:
        out += ["## Controls with evidence", "", "| Control | Status | Evidence |"]
        out += ["| --- | --- | --- |"]
        out += [f"| {c['id']} {c['name']} | {s} | {_cell(d)} |" for c, s, d in closed]
        out += [""]
    return "\n".join(out).rstrip("\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Assess one AI use case from its intake form.")
    parser.add_argument("intake", type=Path)
    parser.add_argument("--today", type=date.fromisoformat, default=None,
                        help="assess as of this date, YYYY-MM-DD (default: today)")
    args = parser.parse_args(argv)
    try:
        form = json.loads(args.intake.read_text(encoding="utf-8"))
        print(render(form, args.today or date.today()))
    except (OSError, ValueError, KeyError) as exc:
        print(f"assess: {args.intake}: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
