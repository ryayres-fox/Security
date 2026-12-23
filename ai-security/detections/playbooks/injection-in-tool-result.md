# Injection text in a tool result

Rule: [Sigma](../rules/injection-in-tool-result.sigma.yml) · [KQL](../rules/injection-in-tool-result.sentinel.yaml)

## What fired

The model read text from a tool that looks like instructions to it. The user did
not write that text. **Medium.** On its own this is an attempt. If
`action-after-injection` fired for the same user, start there.

## Be ready

- Know who owns each source the tools read, and how to take a page out of search.
- The app keeps its conversations, under its own access rules. The gateway's log
  has none of the words.
- The tool gate is what limits the damage. Check that the tool policy is current.

## Detect

- Open the conversation in the app by `RequestIds`. Read what the tool returned.
- Find the source: which page, ticket or file, who last changed it, and when.
- Search for other users who got it:

```kql
AIGateway_CL
| where event == "request" and tostring(signals) contains "\"tool:"
| summarize Users = make_set(subject) by bin(TimeGenerated, 1h)
```

- A course on prompt injection is a false alarm. A printer guide is not.

## Respond

- Take the source out of search. Keep a copy first, with its change history.
- If an outsider could write to it, treat it as an incident and look for more.
- If an employee's account wrote it, ask them. If they did not do it, the account
  is the incident.

## Recover

- Restore the last good version of the source and put it back in search.
- Tell the users who got the answer if it could have misled them.

## Improve

- Add the text to the [injection corpus](../../prompt-injection/corpus.json).
- Ask why that person could write to something the model reads.
- If the gateway missed similar text, it is a pattern. Expect misses.
