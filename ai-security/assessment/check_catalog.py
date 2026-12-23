"""Fail if the control catalog claims something it cannot back up.

    python ai-security/assessment/check_catalog.py

A control must have an owner, a mapping to every framework (or a written reason
it has none) and a test. Every identifier must be one the publisher issued,
from `frameworks.json`. Every automated test it names must exist, and the
control must say what that test leaves to check in a deployment. Every OWASP
risk must have a control, or a written reason it has none.
"""
from __future__ import annotations

import ast
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
FRAMEWORKS = ("nist_ai_rmf", "owasp_llm", "owasp_agentic", "mitre_atlas")
COVERED_IN_FULL = ("owasp_llm", "owasp_agentic")


def _text(value: object) -> str:
    return value.strip() if isinstance(value, str) else ""


def _test_exists(node: str, repo: Path) -> bool:
    path, _, name = node.partition("::")
    file = repo / path
    if not name or not file.is_file():
        return False
    tree = ast.parse(file.read_text(encoding="utf-8"))
    return any(isinstance(n, ast.FunctionDef) and n.name == name for n in tree.body)


def _check_test(where: str, test: object, repo: Path) -> list[str]:
    if not isinstance(test, dict):
        return [f"{where}: no test"]
    if test.get("kind") == "automated":
        nodes = test.get("tests") or []
        if not nodes:
            return [f"{where}: automated, and names no test"]
        found = [f"{where}: no such test: {n}" for n in nodes if not _test_exists(n, repo)]
        if not _text(test.get("leaves")):
            found.append(f"{where}: does not say what its test leaves to check in the deployment")
        return found
    if test.get("kind") == "procedure":
        return [
            f"{where}: a procedure must say {what}"
            for key, what in (("do", "what to do"), ("fails_if", "what counts as failing"))
            if not _text(test.get(key))
        ]
    return [f"{where}: test kind {test.get('kind')!r} is not automated or procedure"]


def problems(catalog: dict, frameworks: dict, questionnaire: dict, repo: Path = REPO) -> list[str]:
    """Everything wrong with the catalog. Empty means it holds."""
    found, seen, cited = [], set(), {f: set() for f in FRAMEWORKS}
    levels = {q["id"] for q in questionnaire["levels"]}
    facts = {q["id"] for q in questionnaire["facts"]}
    for control in catalog["controls"]:
        where = control.get("id") or f"unnamed control {control.get('name')!r}"
        if where in seen:
            found.append(f"{where}: used twice")
        seen.add(where)
        found += [
            f"{where}: no {key}"
            for key in ("name", "statement", "owner")
            if not _text(control.get(key))
        ]
        for key, want in control.get("applies", {}).items():
            level = key in levels and type(want) is int and 0 <= want <= 3
            if not level and not (key in facts and type(want) is bool):
                found.append(f"{where}: applies when {key}={want!r}, not an answer on the form")
        for framework in FRAMEWORKS:
            ids = control.get("maps", {}).get(framework)
            if isinstance(ids, dict):
                if not _text(ids.get("none")):
                    found.append(f"{where}: {framework} is empty with no reason")
                continue
            if not ids:
                found.append(f"{where}: no {framework} mapping")
                continue
            cited[framework] |= set(ids)
            found += [
                f"{where}: {i} is not in {frameworks[framework]['version']}"
                for i in ids
                if i not in frameworks[framework]["ids"]
            ]
        found += _check_test(where, control.get("test"), repo)
    excused = catalog.get("not_covered", {})
    for framework in COVERED_IN_FULL:
        for risk in frameworks[framework]["ids"]:
            if risk in cited[framework]:
                if risk in excused:
                    found.append(f"{risk}: listed as not covered, and a control cites it")
            elif not _text(excused.get(risk)):
                found.append(f"{risk}: no control covers it and no reason is given")
    return found


def main() -> int:
    catalog, frameworks, questionnaire = (
        json.loads((HERE / name).read_text(encoding="utf-8"))
        for name in ("controls.json", "frameworks.json", "questionnaire.json")
    )
    found = problems(catalog, frameworks, questionnaire)
    for line in found:
        print(line, file=sys.stderr)
    if found:
        print(f"catalog check failed: {len(found)} problem(s)", file=sys.stderr)
        return 1
    controls = catalog["controls"]
    automated = sum(c["test"]["kind"] == "automated" for c in controls)
    print(f"catalog check passed: {len(controls)} controls, {automated} with automated tests, "
          f"{len(controls) - automated} with a written procedure")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
