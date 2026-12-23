# AI misuse detections

Five alerts for the [AI gateway's](../gateway/) log. Each one is written twice, in
KQL for Microsoft Sentinel and in Sigma for other tools, and each has a one-page
playbook for the person who gets the alert.

```mermaid
graph LR
  A["Attacks and normal use"] -->|"1 sent through"| B["AI gateway"]
  B -->|"2 log lines"| C["Saved logs"]
  C -->|"3 same lines"| D["Sigma in SQLite"]
  C -->|"4 same lines"| E["KQL in Kusto"]
  D -->|"5 users found"| F["Compare"]
  E -->|"6 users found"| F
  F -->|"7 pass or fail"| G["Build"]
```

Key: the traffic is invented, and the log lines are what the real gateway writes
for it (1, 2). Both versions of a rule run on the same lines (3, 4). They must
name the same users as each other, and as the scenario says (5, 6, 7).

| Alert | Fires when | Level | Playbook |
| --- | --- | --- | --- |
| Injection text in a tool result | A tool gave the model text that looks like instructions | Medium | [page](playbooks/injection-in-tool-result.md) |
| Repeated jailbreak attempts | One user tries three times in ten minutes | Medium | [page](playbooks/repeated-jailbreak-attempts.md) |
| Secret in an answer | The gateway removed a card, identity number, key or token from an answer | High | [page](playbooks/secret-in-answer.md) |
| Spike in denied tool calls | Five refused in five minutes for one user | Medium | [page](playbooks/denied-tool-call-spike.md) |
| Allowed action after injection | The model read injection text, then did something the user is allowed to do | High | [page](playbooks/action-after-injection.md) |

The last one matters most. The [tool gate](../prompt-injection/) stops what a user
may not do. It cannot stop an attacker who asks for something the user may do. That
is left for a person to see, and this is how they see it.

## What this shows

- **Each rule fires on an attack and is quiet on normal use.** There are 11 logs,
  and every rule runs on all of them. Beside each attack is a log that nearly
  matches: four denials and not five, the action before the injection, two people
  with the same name at two companies.
- **The logs can tell a good rule from a slightly worse one.** The tests weaken the
  rules 53 ways, such as a longer window, one kind of secret left out, or no check
  on the company. Each change must give a wrong answer on at least one log.
- **Two engines have to agree.** KQL runs in Microsoft's own engine. Sigma is turned
  into SQL by [pySigma](https://github.com/SigmaHQ/pySigma) and runs in SQLite.
- **Windows slide.** Counting in fixed five-minute blocks misses a burst that falls
  across two of them. The attack logs are timed to do that. A test also checks that
  each Sentinel lookback covers the rule's window and the wait between runs.
- **An alert gives you a place to start.** Each one names the user, the address, the
  times and the requests.

## Verify it in 5 minutes

From the root of the repository, with Python 3.11 or later:

```bash
pip install pytest==9.0.3 pysigma==2.5.0 pysigma-backend-sqlite==2.3.0

# 1. Every Sigma rule on every log. It prints who was found.
python ai-security/detections/run_rules.py

# 2. The tests. The KQL ones are skipped without the engine.
python -m pytest ai-security/detections -q
```

To run the KQL too, you need Docker on an Intel or AMD machine. Microsoft's image
does not support ARM. Passing `ACCEPT_EULA=Y` accepts
[its licence](https://aka.ms/adx.emulator.license), so read that first.

```bash
docker run -d -e ACCEPT_EULA=Y -m 4G -p 127.0.0.1:8080:8080 \
  mcr.microsoft.com/azuredataexplorer/kustainer-linux:latest
export KUSTO_URL=http://127.0.0.1:8080
python ai-security/detections/run_rules.py
```

The build does this on every change, in the job named "detections fire in both
engines". There, a missing engine is a failure and not a skip.

Then break something. In `rules/denied-tool-call-spike.sigma.yml`, change `gte: 5`
to `gte: 4` and run the first command again.

## Using them

The KQL expects a table named `AIGateway_CL`. Its columns are listed in
[`run_rules.py`](run_rules.py). They are the
[log's own fields](../gateway/LOG-FORMAT.md), except that `time` becomes
`TimeGenerated`, which every table there must have. The `.sentinel.yaml` files
follow the format of Microsoft's published rule templates.

The thresholds are starting points. Run each rule on a week or two of your own log
before anyone is paged by it.

## The playbooks

They follow NIST SP 800-61 Revision 3 (April 2025). Revision 2 had four phases, and
Revision 3 replaced them with the functions of the Cybersecurity Framework 2.0. It
maps one to the other in its Table 1:

| In the playbook | CSF 2.0 | Phase in Revision 2 |
| --- | --- | --- |
| Be ready | Govern, Identify, Protect | Preparation |
| Detect | Detect | Detection and analysis |
| Respond, Recover | Respond, Recover | Containment, eradication and recovery |
| Improve | Identify (Improvement) | Post-incident activity |

## Limits

- **These have not run in Sentinel.** They ran in the Kusto engine on a build
  machine. Sentinel adds its own limits, a delay before logs arrive, and entity
  mapping, and none of that was tested.
- The logs are small and invented. They show that the logic is right. They say
  nothing about how often a rule would fire in a real company.
- Two of the rules depend on the gateway's patterns for injection text. An attacker
  who words it another way is not seen. The gate still applies.
- If the log stops, every rule goes quiet, and quiet looks like safe. Add an alert
  for no events at all.
- `AtLeast` in two of the alerts is a low count when one user has several bursts.
  Use the start and end times to get the full list.
- In Sigma, the order rule needs a tool that supports `temporal_ordered`. Many do
  not yet. The KQL version has no such need.

Built with an AI coding assistant. The commands above are how to check the result
without taking anyone's word for it.
