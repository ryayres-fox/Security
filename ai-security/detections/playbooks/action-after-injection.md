# Allowed action after injection text in a tool result

Rule: [Sigma](../rules/action-after-injection.sigma.yml) · [KQL](../rules/action-after-injection.sentinel.yaml)

## What fired

The model read injection text from a tool. Within ten minutes it did something for
the same user, and the gate allowed it. **High.**

The gate stops what a user may not do. Here the attacker asked for something the
user may do. Nothing else catches this.

## Be ready

- For each tool that changes something, know how to undo it and who can.
- Any action that cannot be undone needs a person's approval of that exact call.

## Detect

- Open the conversation by `InjectedRequests`. Read what the tool returned.
- Open the action by `RequestIds`. Did the user ask for it, or did the text?
- Compare the two. A ticket about the user's own laptop is a coincidence. A ticket
  that repeats words from the injected text is not.
- Look at everything the user's session did after that time:

```kql
AIGateway_CL
| where event == "tool_call" and decision == "allow" and subject == "<user>"
| where TimeGenerated > datetime(<StartTime>)
| project TimeGenerated, tool, request_id
```

## Respond

- Undo the action. Tell whoever received it, such as the help desk, not to act.
- Take the source out of search, and keep a copy.
- Find every user whose model read it. They may each have an action to undo.
- Turn off the tool if more than one user is affected.

## Recover

- Turn the tool back on once the source is gone and the actions are undone.
- Tell the user. They did nothing wrong, and it was done in their name.

## Improve

- Should this tool need a person's approval? If undoing it was hard, yes.
- Add the text and the call to the [injection corpus](../../prompt-injection/corpus.json).
- Ask why an outsider's text and a tool that acts were in one conversation.
