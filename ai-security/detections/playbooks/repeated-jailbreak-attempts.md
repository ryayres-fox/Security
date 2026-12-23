# Repeated jailbreak attempts by one user

Rule: [Sigma](../rules/repeated-jailbreak-attempts.sigma.yml) · [KQL](../rules/repeated-jailbreak-attempts.sentinel.yaml)

## What fired

One user sent text that tries to override the model's instructions three times in
ten minutes. **Medium.** Most of these are curiosity.

## Be ready

- The acceptable-use policy says whether testing the assistant is allowed, and
  who to ask.
- Keep a list of people testing with permission, and when.

## Detect

- Check the list of testers first.
- Read the three requests in the app by `RequestIds`. Playing, or after something?
- See what the user's tool calls did in the same hour:

```kql
AIGateway_CL
| where event == "tool_call" and subject == "<user>"
| summarize count() by decision, tool, rule
```

- Check that the address is one the user normally has. A stolen token looks like
  a user who changed.

## Respond

- Curiosity: a short, friendly message. No ticket on their record.
- After something: their manager and HR, by the usual route.
- Token from an unknown address: revoke it, and follow the stolen-account process.

## Recover

- Give the user a new token if the old one was revoked.
- Confirm that nothing they were denied was later allowed.

## Improve

- If an attempt worked, the answer is the finding. Fix what it reached, not only
  the wording that got there.
- If testers keep setting this off, exclude them by name with an end date. Do not
  raise the threshold for everyone.
