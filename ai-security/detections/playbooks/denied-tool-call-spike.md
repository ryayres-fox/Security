# Spike in denied tool calls for one user

Rule: [Sigma](../rules/denied-tool-call-spike.sigma.yml) · [KQL](../rules/denied-tool-call-spike.sentinel.yaml)

## What fired

Five tool calls were refused in five minutes for one user. **Medium.** The gate did
its job each time. The alert is about who or what keeps asking.

## Be ready

- Know which app version each user runs. A bad release looks just like this.
- Know how to turn off one tool, one user or one app at the gateway.

## Detect

- Look at the rules that refused the calls:

```kql
AIGateway_CL
| where event == "tool_call" and decision == "deny" and subject == "<user>"
| summarize count() by tool, rule, bin(TimeGenerated, 5m)
```

| Mostly | Probably |
| --- | --- |
| `missing-argument`, `unexpected-argument` | A bug in the app |
| `argument-not-plain` | A small model that filled the call in badly, or a name or address hidden inside a list |
| `missing-scope`, `subject-mismatch` | Someone or something reaching for another person's access |
| `unknown-tool` | Text the model read, or a user, naming tools that do not exist |

- Count the users. One is a person. Many, all at once, is a release.
- Did `injection-in-tool-result` fire first? Then the user may be the victim.

## Respond

- A bug: tell the app team and close it.
- Reaching for access: read the conversation, then speak to the user. Revoke the
  token if it may not be them.
- Injected text: follow `injection-in-tool-result`.

## Recover

- Give access back once the cause is known.
- Look for calls that were allowed in the same hour. Undo any that should not
  have run.

## Improve

- A refused call that should be allowed is a policy fix. Make it in the policy,
  with a test, not by widening the user's scopes.
- Tune the number to your own traffic. Five in five minutes is a starting point.
