# AI use-case assessment kit

Someone wants to use an AI system. This kit turns their answers to twelve
questions into one of four decisions, and says what would change it.

```mermaid
graph LR
  A["Intake form"] -->|"1 answers"| B["Risk tier"]
  A -->|"2 answers"| C["Hard stops"]
  B -->|"3 low, medium, high"| D["Decision"]
  A -->|"4 picks the controls"| E["Control catalog"]
  E -->|"5 evidence for each"| D
  C -->|"6 any one blocks"| D
  D -->|"7 open controls"| A
```

Key: the same answers always give the same decision (1 to 6). The record goes
back to the owner with what is still open, and they come back with evidence (7).

| Decision | When | What it means |
| --- | --- | --- |
| **Approve** | Low risk, every required control has evidence | It may run as described |
| **Monitor** | Medium or high risk, every required control has evidence or a dated acceptance | It may run, with an earlier review |
| **Restrict** | A required control is still open | It may run only with the parts that depend on that control turned off. If the control covers the whole system, someone must accept it in writing first |
| **Block** | A hard stop | It may not run. The record says what would lift it |

## What this shows

- **A decision you can argue with.** [`rubric.md`](rubric.md) gives every rule
  and the reason for it, and [`assess.py`](assess.py) is the same rules as code.
- **A catalog that has to back itself up.** [`controls.json`](controls.json)
  has 18 controls. Each has an owner, a test, and the identifiers it answers in
  NIST AI RMF, the two OWASP lists and MITRE ATLAS, or a written reason it has
  none. [`check_catalog.py`](check_catalog.py) fails the build if one does not.
- **One assessment worked through.** An invented
  [IT help-desk agent](examples/helpdesk-agent/assessment.md) that can reset
  passwords. It is restricted, for reasons that took reading the design to find.
- **The kit saying no and saying yes.** A
  [meeting note-taker](examples/meeting-notetaker/record.md) found already in
  use is blocked. [Release-note drafts](examples/release-notes-draft/record.md)
  are approved with two controls.

## Verify it in 5 minutes

From the root of the repository, with Python 3.11 or later and pytest:

```bash
# 1. Every control has an owner, a real test and identifiers that exist.
python ai-security/assessment/check_catalog.py

# 2. Assess the help-desk agent. It should say RESTRICT.
python ai-security/assessment/assess.py ai-security/assessment/examples/helpdesk-agent/intake.json

# 3. The rubric, the catalog check and the help-desk agent's tool policy.
python -m pytest ai-security/assessment -q
```

Then break something and watch it fail. In `controls.json`, change
`LLM03:2026` to `LLM03` and run the first command again.

## What the frameworks are, and which edition

The identifiers in [`frameworks.json`](frameworks.json) were copied from each
publisher on 22 December 2026.

| Framework | Edition | Note |
| --- | --- | --- |
| NIST AI RMF | 1.0, NIST AI 100-1 | The final version. A draft successor, SI RMF 2.0 (NIST SP 2400-101), is open for comment until 8 February 2027 |
| OWASP Top 10 for LLM Applications | 2026 | It renumbers the 2025 list, so every identifier here carries its year |
| OWASP Top 10 for Agentic Applications | 2026 | |
| MITRE ATLAS | 2026.11 | |

The year matters. Excessive Agency was LLM06 in 2025 and is LLM03 in 2026, and
LLM06 is now Unbounded Consumption. The corpus in
[`../prompt-injection/`](../prompt-injection/) uses the 2025 numbers.

## Limits

- The answers are what someone wrote on a form. The kit cannot tell a wrong
  answer from a right one. The assessor's job is to check them.
- "Met" means the record names some evidence. A person still has to read it.
- 11 of the 18 controls are tested by a written procedure, because the thing to
  test is a contract, a drill or a system this repository does not have. The 7
  with automated tests each say what the test leaves to check in a deployment.
- It assesses one agent at a time. Agents that call each other (ASI07) are out
  of scope, and the catalog says so.
- It has been used on the invented cases here, not in a company.
- It is a security assessment. Privacy, legal and fairness reviews are separate,
  and the kit does not replace them.

The mappings use titles from OWASP (CC BY-SA 4.0) and MITRE ATLAS (Apache 2.0).
Built with an AI coding assistant. The commands above are how to check the
result without taking anyone's word for it.
