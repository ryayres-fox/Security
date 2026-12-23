# Security

[![ci](https://github.com/ryayres-fox/Security/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/ryayres-fox/Security/actions/workflows/ci.yml)

Security engineering, built as code.

I'm Ryan Ayres. My path into security started in Air Force intelligence — forward-deployed threat
analysis in a combat theatre, where a wrong assessment had consequences — and ran through a
network-security degree, a master's in cybersecurity and an MBA into two decades of building and
defending production systems: state government, payments, manufacturing OT, and regulated SaaS. The
work spans cloud infrastructure security, compliance engineering and AI security.

This repository shows how I work: reference implementations, working tooling, and the home lab where I
test things I can't test anywhere else.

**Everything here is written from public standards and runs against synthetic targets.** Nothing in
this repository is derived from, copied from, or descriptive of any employer's environment.

---

## Start here

**Hiring, and have five minutes?** Start with [`ai-security/`](ai-security/). Its demos need Python 3.11
or later and nothing else: no key, no account and no network.

```bash
git clone https://github.com/ryayres-fox/Security.git && cd Security
python3 ai-security/gateway/demo.py    # an AI gateway, and what it does with good and bad requests
python3 ai-security/mcp/attacks.py     # 11 attacks on a weak MCP server, then on a hardened one

pip install pytest                     # in a virtual environment
python3 -m pytest ai-security -q       # the tests behind both, and the rest of the folder
```

Then open the piece closest to the role:

| If the role covers | Open | Look for |
| --- | --- | --- |
| Approving AI use cases | [Help-desk agent assessment](ai-security/assessment/examples/helpdesk-agent/assessment.md) | A decision to restrict, and the seven things that would change it |
| Guardrails for AI apps | [AI gateway](ai-security/gateway/) | Each control, and the test that fails without it |
| Agents and MCP | [MCP server security](ai-security/mcp/) | The threat model, and what each attack gets |
| AI red teaming | [Red-team loop](ai-security/red-team/) | What got out, what was accepted and why, and where the tools were wrong |
| Detection and response | [AI misuse detections](ai-security/detections/) | KQL and Sigma that CI runs in real engines, with a playbook for each |
| Cloud and compliance | [Reference architecture](reference-architecture/) | Terraform next to the NIST SP 800-53 controls it enforces, and the [coverage report](docs/control-coverage.md) |
| AppSec and vulnerability management | [Findings normalizer](findings-normalizer/) | Seven scanners' output in one record, and a gate on it |

Here for something else:

- **Learning security, on any budget:** [stepping stones](docs/stepping-stones.md) is a degree-free path
  with at-home labs. Then the [study guides](docs/study/), the [home lab](homelab/), and
  [scanning without a commercial platform](docs/without-a-commercial-platform.md).
- **Interested in the method:** [silent-failure patterns](docs/silent-failure-patterns.md) (*"could this
  check have failed?"*) and the [threat model](docs/threat-model.md), written for non-specialists.
- **Adopting a piece:** [scanner strategy](docs/scanner-strategy.md) and
  [operating the scan flow](docs/operating-the-scan-flow.md).

---

## What's here

| | |
| --- | --- |
| **[`ai-security/`](ai-security/)** | Controls for AI apps and agents, the alerts on them, and the attacks run at them. Also the assessment kit that decides which a use case needs |
| **[`reference-architecture/`](reference-architecture/)** | A FedRAMP Moderate–aligned AWS security foundation as Terraform modules, with controls mapped to NIST SP 800-53 Rev 5 |
| **[`findings-normalizer/`](findings-normalizer/)** | A Python tool that ingests seven scanners and normalizes them into one system of record with stable identity, history, ownership and dedupe |
| **[`policies/`](policies/)** | Custom Checkov policies, and the tests that prove they load *and* fire |
| **[`semgrep/`](semgrep/)** | Custom SAST rules, with the same load-and-fire proof plus a false-positive gate |
| **[`tools/`](tools/)** | The control-coverage generator, the repo-hygiene gate, and the script that sets this repository's branch protection |
| **[`homelab/`](homelab/)** | A costed, sequenced NSM build — purchase order, reversible deployment, and a pre-purchase maintenance assessment. Written to be adopted |
| **[`lab-journal/`](lab-journal/)** | The virtual version, built in public: a dated build-and-test journal of a logging gateway, a Malcolm sensor on a mirror of every lab segment, and a RAG app as the target. Failures stay in |
| **[`docs/`](docs/)** | The written guidance — grouped by purpose in [Documentation](#documentation) below |

**A companion repository.** [`ryayres-fox/squawk`](https://github.com/ryayres-fox/squawk) takes the
argument in [`findings-normalizer/`](findings-normalizer/) and makes a tool of it: a local, single-user
program that runs open-source scanners at a repository, a directory, a container image or a live
target. It is built on one rule: a scanner that did not run must never look like a scanner that found
nothing. Every stage reports what it examined as well as what it found, and a zero over nothing is
shown as a gap. Its charter has seventeen invariants, and each names the test that fails when it is
broken. It is released as one file, `squawk.pyz`, and it writes SARIF 2.1.0.

### Run it

```bash
pytest findings-normalizer/tests ai-security tools -q   # needs pytest
pytest policies -q                                      # needs checkov too
pytest semgrep -q                                       # needs semgrep too
python tools/control_coverage.py --check \
  --component .github/controls.yaml                     # every component declares its controls
checkov -d reference-architecture/ --compact            # 0 failed, 10 skipped-with-reason

cd findings-normalizer && pip install -e .
findings-normalize ingest --tool trivy --input samples/trivy.json
findings-normalize report --format html --out report.html
findings-normalize gate --fail-on critical,high         # exits 1
```

---

## AI security

Most published AI-security guidance is about making the model behave: better instructions, a
classifier on the input. That work has value, but it fails without a sign, and each result expires
with the next model upgrade.

The controls in [`ai-security/`](ai-security/) assume that the model has already been taken over by
something it read. Then they ask what still holds. The answer is ordinary code between the model and
anything that matters: a filter applied before a search is ranked, and a permission check that no
prompt can reach.

![AI security controls](docs/diagrams/ai-security.svg)

| Step | Piece | What it does |
| --- | --- | --- |
| Decide | [Assessment kit](ai-security/assessment/) | Turns twelve answers about a use case into approve, monitor, restrict or block. Every control in its catalog names an owner, a test and the framework entries it answers |
| Control | [Gateway](ai-security/gateway/) | Sits between an app and a model. It refuses the request if any of its own checks breaks |
| Control | [Tool gate](ai-security/prompt-injection/), [tenant isolation](ai-security/tenant-isolation/) | Decide what a tool call may do, and whose documents a search may return |
| Control | [MCP server](ai-security/mcp/) | One server written twice. The 11 attacks that work on the weak one get nothing from the hardened one |
| Detect | [Detections](ai-security/detections/) | Five alerts on the gateway's log, tested in the engines that run them |
| Attack | [Red-team loop](ai-security/red-team/) | Public tools run at the gateway. Each attack that got out was fixed or accepted, and is now a test |

This is lab work. The companies and data are invented, and no production system has run it. The
five newest pieces (the kit, the gateway, the MCP server, the detections and the red-team loop) were
built with an AI coding assistant. Each README says so and gives the commands to check it. Two notes go with them: the
[OWASP Agentic Skills Top 10](docs/agentic-skills-top-10.md) mapped to these controls, and
[keeping a guardrail enforced on every session](docs/ai-baselines-across-sessions.md).

---

## The idea

Most compliance evidence is *reconstructed* — someone goes hunting for screenshots the month before
an audit. That's expensive, it's stale the moment it's captured, and it tells you nothing about
whether the control was holding in between.

The alternative is to make the system produce its own evidence continuously:

```mermaid
flowchart LR
    A[Control requirement<br/>NIST 800-53 Rev 5] --> B[Terraform module<br/>enforces it]
    B --> C[controls.yaml<br/>declares the claim + evidence]
    C --> D[CI gate<br/>fails fast on regression]
    D --> E[Scanners emit findings]
    E --> F[Normalizer<br/>one system of record]
    F --> G[Coverage report<br/>generated, dated, mapped]
    G -.verifies.-> A
```

The loop closes. A control isn't "documented," it's *enforced*, and the artifact proving it was
enforced falls out of the pipeline rather than being assembled by hand.

![CI gates](docs/diagrams/ci-gates.svg)

---

## Proving the control fired

Security work is usually judged on coverage — is there a scanner, a policy, a detection. Coverage
is the easy half, and it is the half that shows up in a review.

The hard half is assurance: is that control still doing anything *today*? The failure mode is not a
control that breaks loudly, it is one that reports success while enforcing nothing. A policy loader
that registers zero checks still scans, finishes, and turns CI green. A rule whose pattern was
correct when written is inert after the refactor that renamed what it matched, and it fails in
exactly the way a clean codebase looks.

So every control here is paired with something whose job is to break it. Custom policies and SAST
rules must **register** *and* **fire on a known-bad fixture** — a check that loads and never
matches is the same defect moved one step along — and the SAST rules must stay quiet on the
compliant fixture, which has already caught a rule flagging the correct way to read a tenant id. A
canary asserts the scanner still catches a planted defect; a coverage floor pins the denominator so
a config edit cannot quietly shrink scope; a zero has to be enumerated, never inferred from an
empty file. CI fails if a Terraform module declares no control, if a declared control carries no
evidence, or if the committed coverage report has drifted from what the code generates.

None of this is novel. The contribution is applying it consistently and publishing what it found:
[`docs/silent-failure-patterns.md`](docs/silent-failure-patterns.md) collects four controls that
reported success while enforcing nothing, **three of them defects in this repository's own code.**

---

## Reference architecture

![Reference architecture](docs/diagrams/reference-architecture.svg)

Every diagram here is **generated** by [`tools/render_diagrams.py`](tools/render_diagrams.py) and
diffed in CI. A diagram exported from a drawing tool is a screenshot of what was true the day
someone opened it; the first refactor makes it quietly wrong, in a place nobody thinks to check.
A stale diagram fails the build.

---

## From standard to enforced control

![Standards to code](docs/diagrams/standards-to-code.svg)

The translation from architecture space to engineering space is where control claims go to die, and
the join that breaks is between **decision** and **module** — a control family becomes a resource
argument, and nothing checks the translation. Here every module declares its controls next to the
code, every claim names its **evidence**, and CI fails if a module has Terraform and no declaration.

---

## Data flow and protection

![Data flow and protection](docs/diagrams/data-flow.svg)

A data-flow diagram is only useful if each flow names its control. The hop with no label is the one
to ask about — an unlabelled arrow usually means nobody decided, not that nothing applies.

---

## Control coverage

Generated by [`tools/control_coverage.py`](tools/control_coverage.py) from each component's
`controls.yaml` — see the full report in [`docs/control-coverage.md`](docs/control-coverage.md).
CI fails if a module has Terraform but no declared controls, if a control has no evidence field, or
if the committed report has drifted from what the code generates. **The CI scanning estate is a
component too** — it declares its controls in [`.github/controls.yaml`](.github/controls.yaml),
held to the same evidence rule.

| 800-53 family | Implemented by | Proven by |
| --- | --- | --- |
| **AC** — Access Control | `iam-baseline` | boundary denies escalation; wildcard subjects rejected at plan time |
| **AU** — Audit & Accountability | `audit-logging` | log-file validation, Object Lock COMPLIANCE, tamper denies in the boundary |
| **IA** — Identification & Authentication | `iam-baseline` | OIDC federation, static-credential creation denied |
| **SC** — System & Comms Protection | `audit-logging` | TLS-only bucket policies, CMK encryption |
| **SI** — System & Information Integrity | `audit-logging`, `findings-normalizer`, `security-pipeline` | SNS notification path; findings gate blocks on critical/high (SI-2) |
| **RA** — Risk Assessment | `security-pipeline` | scanners run every change; canaries assert they were looking (RA-5, RA-5(3)) |
| **SA** — System & Services Acquisition | `security-pipeline` | SAST / secrets / IaC gates block merge; policies under test (SA-11, SA-11(1), SA-15) |
| **CM** — Configuration Management | `security-pipeline` | IaC scanning, `soft_fail=false` (CM-6) |
| **CA** — Assessment, Authorization & Monitoring | `security-pipeline` | durable append-only findings record (CA-7) |

**What this deliberately does not claim:** that any control is *satisfied*. It reports what is
implemented and enforced. Satisfaction is an assessor's judgment involving policy, procedure and
scope that live outside a repository, and conflating the two is how organizations get surprised at
assessment.

---

## Policy exceptions

Ten Checkov checks are skipped across the two modules. Every one of them is skipped **inline, at the
resource, with a written reason** — never with `soft_fail` — and every one is declared in
`controls.yaml` so it appears in the generated coverage report.

That is the practice worth showing. An exception you can read and argue with is a control decision.
An exception you can't see is a gap.

---

## Which scanners, and why

![Scanner sequencing](docs/diagrams/scanner-sequence.svg)

Seven scanners is a lot, and listing them without saying what any of them is *for* is the norm and
useless to anyone deciding what **they** should run.

[`docs/scanner-strategy.md`](docs/scanner-strategy.md) is written for someone who has not done this
before — every term defined on first use, categories before tools. It covers what each scanner
looks at, when in the pipeline it can possibly run, why overlapping tools are deliberate, and the
half that usually goes unwritten: **when not to use each one.**

Two things it insists on:

- **An unactioned scanner is worse than none.** It creates triage debt and a false impression of
  coverage. One tuned scanner beats five untuned ones, because the failure mode of too many is that
  people stop reading any of them.
- **Scanners raise the floor, not the ceiling.** They cannot catch business logic flaws, an
  authorization check that is correct-looking and checks the wrong object, a *missing* control, or
  a control that stopped running. That is why the threat model and the review standard sit beside
  the tooling here.

**No budget for Wiz or Tenable?**
[`docs/without-a-commercial-platform.md`](docs/without-a-commercial-platform.md) maps every
commercial capability to its open-source seat, says plainly where open source *stops* (the
attack-path graph and agentless runtime you don't get), and points to the integrity loop as the one
thing a careful open-source estate has that a green platform dashboard often doesn't.

---

## Findings normalization

![Findings normalization](docs/diagrams/findings-pipeline.svg)

---

## How changes get in

A short-lived branch → a pull request → **main**. `main` takes no direct push, force-push or
deletion, from the owner either. Eleven CI checks are required, and `main` is locked between merges. The rules live in
[`tools/apply_branch_protection.py`](tools/apply_branch_protection.py) rather than in a settings
page, and `--check` reports drift — because the interesting failure is not "protection was never
configured", it is "protection was configured and then quietly relaxed."

Full model, including two honest limitations of a single-author repository, in
[`docs/branching.md`](docs/branching.md).

---

## Metrics

[`docs/metrics.md`](docs/metrics.md) is generated from the tracked tree, and **every row names its
unit**. "Test functions" and "collected cases" are different numbers; "resource declarations" and
"live instances" are different numbers. A figure that cannot survive *"how did you count that?"*
should not be quoted, and the fastest way to fail that question is to never have decided what was
being counted.

CI diffs the file against a fresh run, so a stale metric fails the build.

---

## What needs a security review

![Review triage](docs/diagrams/review-triage.svg)

Published so engineers can self-serve the answer, and so a hold is never a surprise. The blocking
list is not a list of important things — it is the list of changes where a mistake is **silent and
expensive to reverse**.

A blocking finding clears exactly two ways: fixed, or accepted in writing with an owner, a
compensating control and an expiry. There is no third path. Full triage in
[`docs/review-standard.md`](docs/review-standard.md).

That's for code changes. For anything you *bring in* — an app, an integration, a vendor — there's a
fill-in intake covering purpose, maintenance, certifications, permissions, data handling, and how
it's secured on their side or ours: [`docs/software-review-template.md`](docs/software-review-template.md).

---

## Threat model

![Trust boundaries](docs/diagrams/threat-model.svg)

[`docs/threat-model.md`](docs/threat-model.md) is written to be read by people who do not work in
security — because that is the audience that has to fund the work, and most threat models cannot be
read by them.

Three things it does differently, set out as a reusable method in
[`docs/threat-model-method.md`](docs/threat-model-method.md):

- **It leads with the consequence, not the mechanism.** "One customer reads another customer's
  documents", not "IDOR in the retrieval path."
- **Every threat carries the sentence you would have to say publicly if it happened.** That does
  more prioritisation work than any severity scale, and it is self-evident to everyone in the room.
- **It separates "we have a control" from "the control is running."** Almost no threat model does,
  and those two diverge silently — four times in this repository's own code.

Every row ends in a decision state, and the ones marked *needs a decision* are pulled into their own
section with options, costs and a recommendation. A threat model is a request, not a report.

---

## Incident response

![Incident response — modernised lifecycle](docs/diagrams/incident-response.svg)

A swimlane IR process I drew in 2017, **remapped onto the current standard**. NIST SP 800-61r3
(2025) retired the linear lifecycle for the CSF 2.0 functions — a continuous cycle with **Govern**
wrapping it — so the interesting part of [`docs/incident-response.md`](docs/incident-response.md) is
*what changed and why*: the responsibilities (the swimlanes) carry over unchanged, the framing is
brought current, and the loop is drawn closing back on itself instead of ending. The write-up shows
the **original swimlane and the remapped version side by side** — both generated, both diffed in CI.
Modernising old work against the current revision is itself the point.

---

## Home lab

Most of the above is cloud and enterprise. This is the other half: a network I own end to end, where
I test the things I can't test at work and keep the same rigor on a smaller blast radius.

[`homelab/`](homelab/) is a designed, costed and sequenced NSM build — and it is written to be
**adopted, not admired**. Most home-lab writeups are a parts list and a diagram. This one is a
purchase order with prices, a deployment sequence where every step is reversible, and a
pre-purchase maintenance assessment.

Three ideas in it transfer straight to production work:

- **Buy insight before you buy change.** The first 44% of the budget delivers full traffic
  visibility with *zero* change to how the network routes. Instrument first, change second.
- **Keep the old system as the rollback until the new one has proven itself** — not until it is
  installed.
- **Check the patch cadence before you buy.** That assessment found a device with no coherent
  patch channel, which made it fine as a sensor and disqualifying as the gateway. Maintainability
  decided *where a component was allowed to sit*, not just whether to buy it.

The virtual counterpart runs on one Mac, and [`lab-journal/`](lab-journal/) records building and
testing it as it happens: each entry has the commands, the evidence, and what broke.

---

## The method

One question produced most of what is in this repository:

> **Could this check have failed?**

Not *what did it report*. A control reporting success is not evidence that it ran, and in every
case worth writing down, the output of a control that was doing nothing was indistinguishable from
the output of a control that was working.

Four worked examples, three of them defects in this repository's own code, are in
[`docs/silent-failure-patterns.md`](docs/silent-failure-patterns.md): a custom policy set that
registered zero checks, a scan gate pinned to a commit that does not exist, an ignore file that the
path in question never consulted, and a guard whose correctness quietly depended on the shape of
the workload rather than on anything it guarded.

The question is reusable, which is the point of stating it as a method rather than as a list of
findings. What the answer looks like in code is above, under
[Proving the control fired](#proving-the-control-fired).

## Principles

- **A control that reports clean while enforcing nothing is worse than no control.** Verify the
  enforcement path, not the pass/fail output. [`policies/`](policies/) is the executable form of
  this sentence: it asserts that the policy set *registers*, and that a known-bad fixture actually
  *fails*. Either assertion alone is a fail-open.
- **Name the unit.** "810 resources" means nothing until you say whether that's declarations or live
  instances. Numbers that can't survive "how did you count that?" shouldn't be used.
- **Evidence is a by-product, not a project.** If producing it requires a person, it will be stale.
- **The gate has to be fast or it gets routed around.** Under thirty minutes is a merge gate. Over an
  hour is a nightly job nobody reads.
- **Documentation drift is a defect.** The findings normalizer's tests run its README's commands, and CI
  regenerates the metrics, the coverage report and the diagrams. A doc that stops being true there
  fails the build.

---

## Documentation

The guides in [`docs/`](docs/), grouped by why you'd open them.

### Learn & adopt (written for others)

- [Stepping stones](docs/stepping-stones.md) — a security learning path, degree-free, with four
  at-home labs and a learner's toolbench
- [Study guides](docs/study/) — one mechanism each, at the level of real fields and API calls, with an exercise
- [Virtual security lab](docs/virtual-lab.md) — an isolated VirtualBox lab (Kali + a vulnerable
  target) to practice against, host-only and snapshot-safe
- [Scanning without a commercial platform](docs/without-a-commercial-platform.md) — open source vs
  Wiz / Tenable, and exactly where it stops
- [Staying current](docs/staying-current.md) — the automated briefing habit; currency as a control
- [Federal HACS study set](docs/federal-hacs/) — cheat sheet, study guide, and flashcards for the GSA HACS oral eval / the U.S. federal compliance stack

### How I work (the practice)

- [Scanner strategy](docs/scanner-strategy.md) — which scanners, the sequence, and when *not* to use each
- [Azure Resource Graph hunting](docs/azure-resource-graph-hunting.md) — finding public IPs, any/any SSH/RDP, Defender misconfig, and drift with free agentless KQL
- [Operating the scan flow](docs/operating-the-scan-flow.md) — authorization, scale, and runner / SLA limits
- [Review standard](docs/review-standard.md) — what code changes need a security review, and how a hold clears
- [Software & vendor review template](docs/software-review-template.md) — a fill-in intake for anything you *bring in* (apps, integrations, vendors)
- [Threat model](docs/threat-model.md) (for non-specialists) and the reusable [method](docs/threat-model-method.md)
- [Writing detections](docs/writing-detections.md) — making a detection a control: a schema, a severity×frequency score, and a validation gate
- [Memory forensics](docs/memory-forensics.md) — reading a machine's live state from a RAM capture: acquire-first, prove the OS, walk processes → network → artifacts
- [Malware triage](docs/malware-triage.md) — detonating a sample in a sandbox without lying to yourself: isolation, routing trade-offs, and blind runs that look clean
- [Incident response](docs/incident-response.md) — a 2017 swimlane process modernised to NIST 800-61r3 / CSF 2.0
- [Silent-failure patterns](docs/silent-failure-patterns.md) — controls that report success while enforcing nothing

### Reference

- [Control mapping](docs/control-mapping.md) → generated [coverage report](docs/control-coverage.md)
- [Metrics](docs/metrics.md) — generated from the tree; every row names its unit
- [Branching](docs/branching.md) — how changes get in
- [Diagrams](docs/diagrams/) — generated SVGs, diffed in CI

---

## Contact

[LinkedIn](https://linkedin.com/in/ryan-ayres) · CISSP · GCIH · M.S. Cybersecurity · M.B.A.
