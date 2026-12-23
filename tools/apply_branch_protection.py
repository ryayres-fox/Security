"""Apply branch protection as code, not as clicks in a settings page.

A protection rule configured through the web UI has the same problem as a
control matrix maintained in a spreadsheet: it is correct on the day it is set,
nothing records why, and nobody notices when it changes. This file is the rule
set, it is reviewable in a diff, and re-running it is idempotent.

    python tools/apply_branch_protection.py --repo owner/name
    python tools/apply_branch_protection.py --repo owner/name --check

`--check` reports drift without changing anything, which is the mode worth
running on a schedule: the interesting failure is not "protection was never
configured", it is "protection was configured and then quietly relaxed".

Requires the `gh` CLI, authenticated with admin on the repository.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys

# The check-run names CI produces. These must match the `name:` of each job
# exactly — a required check whose name does not exist is not enforced, it is
# simply never satisfied, and GitHub will happily report the branch as
# protected while the gate you meant to require never runs.
CHECKS = [
    "tests and lint (py3.11)",
    "tests and lint (py3.12)",
    "repo hygiene",
    "custom policies load and fire",
    "custom SAST rules load and fire",
    "control mapping",
    "terraform",
    "IaC scan",
    "secrets scan",
    "normalizer end-to-end",
    "detections fire in both engines",
]

# One long-lived branch, and rules that apply to everyone including the owner.
#
# This replaced a three-branch promotion model (develop -> stage -> main). That
# model is correct for a team with reviewers and a release cadence. With one
# author it produced three or four pull requests per change, each waiting on a
# full CI run, and — worse — a review requirement on main that could only ever
# be satisfied by an admin bypass. A rule you step over every time is not a
# rule, and the bypasses were visible in the history.
#
# So the trade is inverted deliberately:
#
#   required_approving_review_count: 0   a solo author cannot self-approve, and
#                                        a requirement that can only be met by
#                                        bypassing it teaches bypassing
#   enforce_admins: TRUE                 the owner is NOT exempt. No direct
#                                        push, no merging red, no force-push,
#                                        no deletion — for anyone
#   lock_branch: TRUE                    main is read-only between merges. The
#                                        owner unlocks it to merge a reviewed
#                                        pull request, then locks it again
#
# Net effect: strictly stronger than before. Every change goes through a pull
# request and eleven green checks, and there is no path around it, while nothing
# ever deadlocks waiting for a second person who does not exist.
POLICY: dict[str, dict] = {
    "main": {
        "required_status_checks": {"strict": True, "contexts": CHECKS},
        "enforce_admins": True,
        "required_pull_request_reviews": {
            "required_approving_review_count": 0,
            "dismiss_stale_reviews": True,
            # Set EXPLICITLY false, not omitted.
            #
            # Omitting it does not clear it — GitHub retains whatever the branch
            # already had. This policy replaced one that set it true, and the
            # value survived: the merge was refused with "New changes require
            # approval from someone other than the last pusher", which with a
            # single author is unsatisfiable. Exactly the requirement removed
            # two fields up, hiding in an adjacent one.
            #
            # The general lesson: a partial policy is not a policy. State every
            # field you care about, because the ones you leave out keep their
            # old values and a "clean" apply can leave the branch enforcing
            # something nobody chose.
            "require_last_push_approval": False,
        },
        "restrictions": None,
        "required_linear_history": True,
        "allow_force_pushes": False,
        "allow_deletions": False,
        "required_conversation_resolution": True,
        # Stated for the same reason, and it fails the other way: GitHub reads a
        # missing lock_branch as false, so a run without this line unlocks main.
        "lock_branch": True,
    },
}


def gh_api(args: list[str], body: dict | None = None) -> tuple[int, str]:
    cmd = ["gh", "api", *args]
    if body is not None:
        cmd += ["--input", "-"]
    proc = subprocess.run(  # noqa: S603
        cmd,
        input=json.dumps(body) if body is not None else None,
        capture_output=True,
        text=True,
    )
    return proc.returncode, (proc.stdout or proc.stderr)


def apply(repo: str, branch: str, rules: dict) -> tuple[bool, str]:
    code, out = gh_api(
        ["-X", "PUT", f"repos/{repo}/branches/{branch}/protection",
         "-H", "Accept: application/vnd.github+json"],
        rules,
    )
    return code == 0, out


def describe(repo: str, branch: str) -> dict | None:
    code, out = gh_api([f"repos/{repo}/branches/{branch}/protection"])
    if code != 0:
        return None
    try:
        return json.loads(out)
    except json.JSONDecodeError:
        return None


def drift(actual: dict | None, wanted: dict) -> list[str]:
    """List every way the live rules differ from the policy.

    A field GitHub does not return counts as drift. Reading it as a match would
    turn "cannot tell" into "protected".
    """
    if actual is None:
        return ["no protection found, or it could not be read"]
    problems = []

    checks = actual.get("required_status_checks") or {}
    want_checks = wanted["required_status_checks"]
    if missing := set(want_checks["contexts"]) - set(checks.get("contexts") or []):
        problems.append(f"status checks not required: {sorted(missing)}")
    if checks.get("strict") != want_checks["strict"]:
        problems.append(f"strict is {checks.get('strict')}, expected {want_checks['strict']}")

    for key, want in wanted.items():
        if isinstance(want, bool):
            got = (actual.get(key) or {}).get("enabled")
            if got != want:
                problems.append(f"{key} is {got}, expected {want}")

    reviews = actual.get("required_pull_request_reviews")
    if reviews is None:
        problems.append("pull request reviews not required")
    else:
        for key, want in wanted["required_pull_request_reviews"].items():
            if reviews.get(key) != want:
                problems.append(f"{key} is {reviews.get(key)}, expected {want}")

    return problems


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--repo", required=True, help="owner/name")
    ap.add_argument("--check", action="store_true", help="report drift, change nothing")
    args = ap.parse_args(argv)

    failures = 0
    for branch, rules in POLICY.items():
        if args.check:
            problems = drift(describe(args.repo, branch), rules)
            if problems:
                failures += 1
                print(f"  {branch}: DRIFT")
                for p in problems:
                    print(f"      {p}")
            else:
                print(f"  {branch}: matches policy")
            continue

        ok, out = apply(args.repo, branch, rules)
        if ok:
            print(f"  {branch}: protection applied")
        else:
            failures += 1
            msg = out.strip().splitlines()[0] if out.strip() else "unknown error"
            print(f"  {branch}: FAILED — {msg}")
            if "Upgrade" in out or "upgrade" in out:
                print("      Branch protection on a PRIVATE repository requires a paid plan.")
                print("      Either make the repository public, or accept that these rules")
                print("      are documented but not enforced — and say which, out loud.")
    return 1 if failures else 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
