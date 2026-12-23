# The gateway's log

One JSON object to a line. The writer refuses an event that has another field,
a missing field or a value of the wrong shape, and the request is refused with
it. A detection rule can rely on what is written here.

A request that reaches the model writes a `request` line before the model sees
it, a `tool_call` line for each call the model proposed, and a `response` line
before the caller gets anything. A request that is stopped earlier writes one
`request` line with the reason. `request_id` joins them.

## On every line

| Field | Holds |
| --- | --- |
| `schema` | `ai-gateway/2`. It changes if a field is added or changes meaning. In `/1`, `signals` covered the whole conversation |
| `time` | UTC, to the millisecond |
| `event` | `request`, `tool_call` or `response` |
| `request_id` | The same on every line for one request, and in the caller's reply |
| `source_ip` | The address that connected |
| `subject` | The user the token stands for. Null only when there was no good token |
| `tenant` | That user's tenant, or null in the same case |
| `decision` | `allow` or `deny` |

## `request`

| Field | Holds |
| --- | --- |
| `reason` | Why it was refused, or null |
| `status` | The HTTP status of the refusal, or null |
| `model` | The model asked for, or null if the request was not read |
| `prompt_tokens_estimate` | About how much was sent, or 0 |
| `redactions` | How many of each kind were removed from the prompt |
| `signals` | Injection patterns in the new text, as `user:` or `tool:` and a name. `tool:` means the text came from a tool's result. New means after the model's last message |
| `signals_in_history` | The same, for the earlier turns that the app sent again |

## `tool_call`

| Field | Holds |
| --- | --- |
| `tool` | The tool the model named. `not-a-plain-name` or `unreadable` if that is what it was |
| `rule` | `allowed`, or the rule that denied it |
| `redactions` | How many of each kind were removed from the arguments |

## `response`

| Field | Holds |
| --- | --- |
| `reason` | Why the answer was withheld, or null |
| `status` | The HTTP status sent |
| `model` | The model asked for |
| `tokens_counted` | What was charged to the user's daily limit |
| `redactions` | How many of each kind were removed from the answer and the arguments. `unseen_characters` counts terminal codes and invisible text |
| `links_removed` | Links to hosts that are not listed, and links that run code |
| `tool_calls_allowed` | How many went through |
| `tool_calls_denied` | How many did not |
| `duration_ms` | From the request to this line |

## Reasons

| Reason | Status | Means |
| --- | --- | --- |
| `unauthenticated` | 401 | No token, more than one, or one the gateway does not know |
| `request-limit` | 429 | Too many requests in a minute |
| `token-limit` | 429 | This request could pass the user's limit for the day |
| `body-too-large` | 413 | |
| `length-required` | 411 | No single, plain `Content-Length` |
| `not-found` | 404 | Another path or method |
| `invalid-request` | 400 | Not JSON with one reading, or a value of the wrong kind |
| `field-not-allowed` | 400 | A field the gateway does not know |
| `streaming-not-allowed` | 400 | |
| `model-not-allowed` | 400 | |
| `tool-not-allowed` | 400 | The app offered the model a tool the policy does not list |
| `content-not-inspectable` | 400 | An image, a file, or personal data used as a key |
| `model-error` | 502 | The model server failed or answered with something unexpected |
| `gateway-error` | 503 | A step of the gateway broke. The one to page someone for |

## Rules

`unknown-tool`, `missing-scope`, `unexpected-argument`, `missing-argument`,
`argument-not-plain`, `subject-mismatch`, `egress-not-allowlisted`,
`unconfirmed-irreversible-action` and `unissued-confirmation-token` come from the
[tool gate](../prompt-injection/README.md). The gateway adds three:

| Rule | Means |
| --- | --- |
| `unreadable-call` | The arguments were not a JSON object with one reading |
| `tool-call-limit` | Too many tool calls in a minute, allowed or not |
| `tool-not-offered` | A real tool that the app did not offer in this request |

## What is not in it

No prompt, answer, tool argument, token or key. An investigator learns who,
when, which tool and which rule. The words themselves stay in the app, under the
app's own access rules.
