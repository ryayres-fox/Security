# Secret or identity number in a model's answer

Rule: [Sigma](../rules/secret-in-answer.sigma.yml) · [KQL](../rules/secret-in-answer.sentinel.yaml)

## What fired

The model's answer held a card number, a social security number, a key or a token.
**High.** The gateway removed it, so the user did not see it.

The question is where the model got it. The gateway cleans everything sent through
it. So the value came from a place it does not see, or in a form it missed.

## Be ready

- Know what the model can reach without the gateway: its own search index, files,
  and anything it was trained on.
- Know who can turn off each kind of key, and how fast.

## Detect

- `Kinds` says what it was. The value itself is not in the log.
- Find the conversation by `RequestIds`, and the document behind the answer.
- Rule out a made-up example. Test card numbers and sample keys are common in
  how-to pages.
- See who else had one:

```kql
AIGateway_CL
| where event == "response"
| mv-expand found = bag_keys(redactions) to typeof(string)
| where found !in ("email")
| summarize Answers = dcount(request_id) by subject, found
```

## Respond

- A real key or token: turn it off now. Do not wait to learn who saw it.
- Take the document out of the model's index.
- Card or identity numbers: tell the privacy lead. They decide who must be told,
  and the clock may already be running.

## Recover

- Issue a new key, and check what the old one was used for.
- Rebuild the index without the document, and ask the same question again.

## Improve

- Scan the source for the rest. One secret in a wiki is rarely the only one.
- If the value came through the gateway in a form it missed, add that form to its
  tests.
- Ask why the model could search that document at all.
