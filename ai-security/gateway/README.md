# AI gateway

An app that calls a model directly decides for itself what to send, what to
trust and what to log. This puts one place in between, where those rules are
code and the same for every app.

```mermaid
graph LR
  A["App, as a user"] -->|"1 token and prompt"| B["Identity and limits"]
  B -->|"2 allowed request"| C["Clean the prompt"]
  C -->|"3 cleaned prompt"| D["Model"]
  D -->|"4 answer, not trusted"| E["Clean the answer"]
  E -->|"5 proposed tool calls"| F["Tool gate"]
  F -->|"6 what was allowed"| A
  B -->|"7 who, what, decision"| G["Log for the SIEM"]
  F -->|"8 rule for each"| G
```

Key: the request goes out along 1 to 3 and the answer comes back along 4 to 6.
Both directions are checked. The log line (7, 8) is written before the next step
happens, so nothing is sent or returned that was not recorded.

## What this shows

| Control | Enforced in | If you remove it |
| --- | --- | --- |
| Only a known token gets in, and it decides who the user is | [`gateway.py`](gateway.py) | `test_without_one_known_token_nothing_reaches_the_model` fails |
| Requests, tokens and tool calls are capped for each user | [`usage_limits.py`](usage_limits.py) | `test_the_request_limit_stops_one_user_and_not_the_other` fails |
| Only known fields are sent on. Streaming, images and repeated keys are refused | [`wire_format.py`](wire_format.py) | `test_a_request_it_cannot_fully_read_is_refused` fails |
| Personal data and secrets with a known shape are removed, both ways | [`inspection.py`](inspection.py) | `test_personal_data_is_removed_before_the_model_sees_it` fails |
| Links in an answer go only to listed hosts, however they are written | [`inspection.py`](inspection.py) | `test_a_link_that_leaves_the_page_is_removed_however_it_is_written` fails |
| Terminal codes and text that no reader can see are removed, both ways | [`inspection.py`](inspection.py) | `test_hidden_text_in_a_tool_result_does_not_reach_the_model` fails |
| Each tool call is authorized as the user, by the [shared tool gate](../prompt-injection/) | [`gateway.py`](gateway.py) | `test_a_call_the_gate_denies_does_not_reach_the_app` fails |
| An action that cannot be undone needs a person's approval of that exact call, once | [`gateway.py`](gateway.py) | `test_an_approval_is_for_one_user_one_call_one_time` fails |
| Every decision is logged with the user, in [one documented format](LOG-FORMAT.md) | [`audit_log.py`](audit_log.py) | `test_ten_denied_calls_are_ten_log_lines_with_the_user` fails |

**It fails closed.** Thirteen tests each break one step: the limiter, the
redactor, the tool gate, the log and the rest. Each time the caller gets a 503
with no detail. If the step comes before the model, the model is never asked.

**The limits count the most a request could use, before it is sent.** Counting
afterwards lets one large request go far past the cap. The model server's own
count is used only when it is higher than the gateway's.

**What was checked is what runs.** The gateway does not check a request and then
forward the original. It builds a new one from the parts it understood. Tool
arguments are read, cleaned, authorized and written out again.

**Public attack tools have been run at it.** They, and a comparison with two
Markdown parsers, found eight ways out that the tests had missed. Those are fixed.
[`../red-team/`](../red-team/) has each one as a test, next to the ones that were
accepted and why.

**Prompt injection is logged, not blocked.** The gateway notes text that looks
like an attack, and whether it came from the user or from a tool's result. The
[detections](../detections/) turn that into alerts. No decision here depends on it, because a pattern that misses says nothing. The tool
gate is the control, and it holds when the model has been taken over.

## Verify it in 5 minutes

From the root of the repository, with Python 3.11 or later. No key, no network
and nothing to install except pytest.

```bash
# 1. Send requests through it, good and bad, and see what comes back.
python ai-security/gateway/demo.py

# 2. Run the tests.
python -m pytest ai-security/gateway -q     # 306 tests
```

The demo uses a stub in place of a model. The stub is the worst model there is:
it does what an attacker's text would ask for. The tools and the user's rights
are the [help-desk agent's](../assessment/examples/helpdesk-agent/assessment.md),
as its assessment left them. Password reset is held back, so this happens:

```text
a reset of someone else's account  200 denied reset_password: missing-scope; Resetting it now.
```

The model says it is resetting the password. No reset reaches the app. An app
should show `denied_tool_calls` from the reply, because the model's own words
are wrong here.

Then break something. In `gateway.py`, change `if not decision.allowed:` to
`if False:` and run the tests again.

To try your own requests, add `--serve`. It prints an address and two tokens.
`--model-url` and `--model-name` point it at a local OpenAI-compatible server
in place of the stub.

## The same controls in Azure

This is a comparison from Microsoft's documentation, read on 22 December 2026.
I have not run these services against this code.

| Here | In Azure | Difference to know about |
| --- | --- | --- |
| Token to identity | API Management: [`validate-azure-ad-token`](https://learn.microsoft.com/en-us/azure/api-management/api-management-authenticate-authorize-ai-apis) checks a Microsoft Entra token. It can sign in to the model with a managed identity, so there is no model key to keep | Entra tokens expire. The tokens here are fixed strings, which suits a demo |
| Token limits for each user | [`llm-token-limit`](https://learn.microsoft.com/en-us/azure/api-management/llm-token-limit-policy): tokens per minute, or a quota from an hour to a year, on any key you choose | It counts from the model's reply, so requests that arrive together can pass the limit. Each regional gateway counts on its own. A used-up quota is a 403, not a 429 |
| Injection signals | [`llm-content-safety`](https://learn.microsoft.com/en-us/azure/api-management/llm-content-safety-policy) with `shield-prompt="true"`, which uses [Prompt Shields](https://learn.microsoft.com/en-us/azure/ai-services/content-safety/concepts/jailbreak-detection) | It is a trained classifier, and it blocks with a 403. `shield-prompt` is off unless you set it. In Foundry, detection of attacks inside documents is off by default |
| Cleaning the answer | `llm-content-safety` on completions checks for harmful content and your own blocklists | It blocks the whole answer. Removing personal data is a different job, and that policy does not do it |
| Refusing streams | Streaming is supported. The policy checks a sliding window and stops the stream | The reader has already seen the earlier part, and there is no 403 |
| Tool gate | API Management can sit in front of MCP servers and agent APIs, and apply policies there | Checking the arguments against the signed-in user is still yours to write. The [MCP server](../mcp/) here shows one way |
| Log | [LLM logging](https://learn.microsoft.com/en-us/azure/api-management/api-management-howto-llm-logs) to Azure Monitor, and `llm-emit-token-metric` | It can also record prompts and answers, if you turn that on. This log has no field for them. Decide who may read them first |

## Limits

- It is a reference to read and run, not a product. It has no TLS, listens on
  this machine only, and keeps its limits and approvals in memory. A second copy
  would have its own limits, and a restart clears them.
- Patterns find what has a shape. A name, a street address, a password in a
  sentence, or an address written as "carol at example dot com" goes through.
  So does anything encoded, or split across two messages.
- The link filter was compared with two Markdown parsers. A page with another
  parser may see a link where they do not, so the page should also refuse to load
  outside images.
- HTML in an answer is passed on as text. The page has to show it as text.
- A tool argument is one plain value. A tool that takes a list needs a change to
  the gate.
- Tokens are estimated at four bytes each. Text in some languages uses more.
- It sees the calls the model proposes. An app that runs a tool some other way
  goes around it, so the system behind each tool must check the user too.
- There is no approval page. `Approvals.grant` is what one would call.
- Someone with no token is refused and logged, but not slowed down. That belongs
  in front of this.
- It has been run with the stub, with the OpenAI Python client in front of it and
  with a small open model behind it. It has not been run with a production model.

Built with an AI coding assistant. The commands above are how to check the
result without taking anyone's word for it.
