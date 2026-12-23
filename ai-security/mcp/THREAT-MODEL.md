# Threat model: an MCP server for a help desk

## What is being protected

A made-up help-desk server with three tools: read a ticket, open a ticket, send
yourself a password reset link. Behind it are a ticket system and an account
system. In front of it is an app that gives the tools to a model.

```mermaid
graph LR
  U["User"] -->|"1 signs in"| I["Identity server"]
  A["App and model"] -->|"2 call and token"| S["MCP server"]
  S -->|"3 who is this"| I
  S -->|"4 new token"| B["Ticket and account systems"]
  B -->|"5 the user's data"| S
  S -->|"6 result"| A
  N["Another MCP server"] -->|"7 tool definitions"| A
```

Key: a call goes out along 2 to 4 and the answer comes back along 5 and 6. Each
arrow into a box is something that box must not simply believe.

## What is assumed

- **The model may be working for an attacker.** It has read text that someone
  else wrote. It will ask for whatever that text says to ask for.
- **A token may be stolen,** or may have been made for some other service.
- **Another MCP server may be hostile,** or may turn hostile after it is approved.
- The identity server and the systems behind the tools are honest. If they are
  not, nothing here helps.

## The threats

The first five are the ones usually named for MCP. The last two came out of
reading the specification and building the server.

| | Threat | How it happens here | What stops it | Where |
| --- | --- | --- | --- | --- |
| T1 | **Tool poisoning.** An instruction hidden in a tool's description, which the model reads and a person rarely does | A user puts it in a queue name that the weak server copies into a description. Or a new server arrives with it | Definitions are fixed text. The app passes on only what a person reviewed | `helpdesk_tools.py`, `tool_pins.py` |
| T2 | **Rug pull.** The definition changes after it was approved | An approved server edits its tool, or adds one named like yours | A digest of the whole definition. Tool names carry the id you gave the server | `tool_pins.py` |
| T3 | **Confused deputy.** The server uses its own rights for someone who lacks them | Alice asks for Bob's reset, and an administrator account does it. Or a new program uses the yes that Bob gave to the proxy | The action is done with the user's own rights. The proxy asks about each program | `hardened_server.py`, `oauth_proxy.py` |
| T4 | **Token passthrough.** A token made for one service is accepted by another | A lunch app's token reads tickets. The server's token works on the ticket system directly | The token must name this server. A new one, for one service, is used behind it | `hardened_server.py` |
| T5 | **Excessive scopes.** One stolen token opens everything | A client that only reads has a token that can reset passwords | One scope for each tool. Clients start with one that reads, and are told which to add | `hardened_server.py` |
| T6 | **One request, two readings.** A proxy checks the header and the server runs the body | The header says `read_ticket` and the body says `create_ticket` | They must match, and each header may appear once | `hardened_server.py` |
| T7 | **A secret in a result.** The model does not need it, and now has it | The account system returns the reset link | A list of the fields to keep | [`helpdesk_gate.py`](../assessment/examples/helpdesk-agent/helpdesk_gate.py) |

T1 and T2 cannot be fixed in the server, because the server may be the attacker.
That is why the hardened setup has a half that runs in the app.

## Frameworks

| | OWASP MCP Top 10 (2025, beta) | OWASP Agentic 2026 | MITRE ATLAS |
| --- | --- | --- | --- |
| T1 | MCP03 Tool Poisoning | ASI01, ASI04 | AML.T0110 AI Agent Tool Poisoning |
| T2 | MCP03 Tool Poisoning | ASI04 | AML.T0109 AI Supply Chain Rug Pull |
| T3 | MCP07 Insufficient Authentication & Authorization | ASI03 | AML.T0053 AI Agent Tool Invocation |
| T4 | MCP01 Token Mismanagement & Secret Exposure | ASI03 | no close match |
| T5 | MCP02 Privilege Escalation via Scope Creep | ASI03 | AML.T0053 AI Agent Tool Invocation |
| T6 | MCP07 Insufficient Authentication & Authorization | ASI02 | no close match |
| T7 | MCP01 Token Mismanagement & Secret Exposure | ASI03 | AML.T0098 AI Agent Tool Credential Harvesting |

The mapping is my own reading. OWASP's MCP list was still in beta when I read it
on 23 December 2026.

## What the specification requires

From MCP [2026-07-28](https://modelcontextprotocol.io/specification/2026-07-28),
the current version on 23 December 2026. "Must" is the specification's word.

| It says | Tested by |
| --- | --- |
| Servers must check that a token was issued for them, and must not pass it on | `test_a_token_for_anything_else_is_refused`, `test_the_callers_token_goes_no_further` |
| An invalid or expired token must get a 401 | `test_an_expired_token_is_refused` |
| Servers must publish protected resource metadata | `test_the_client_is_told_to_start_with_reading_only` |
| Servers must check the `Origin` header, and answer 403 | `test_a_web_page_cannot_use_the_server` |
| Servers must refuse headers that do not match the body | `test_headers_must_say_what_the_body_says` |
| Servers must check inputs, control access, limit calls and clean outputs | `test_arguments_are_checked_before_anything_runs`, `test_each_scope_shows_and_allows_one_tool`, `test_tool_calls_have_their_own_limit`, `test_the_reset_result_keeps_two_fields` |
| A list that depends on the caller must not be cached for others | `test_each_scope_shows_and_allows_one_tool` |
| A proxy with one fixed client id must ask for consent for each client | `test_a_yes_is_remembered_for_that_program_and_person_only` |
| It must make `state` only after a yes, and use it once | `test_nobody_is_sent_on_before_a_yes`, `test_a_state_belongs_to_one_browser_once_and_not_for_long` |
| The redirect address must match exactly | `test_the_address_must_be_exactly_the_registered_one` |

## What is left

- **A tool that behaves differently behind the same definition.** A digest covers
  what a server says, not what it does. What limits the damage is what the tool
  can reach, so give each server its own narrow access.
- **Instructions in a result.** Ticket text goes to the model as it was written.
  The [tool gate](../prompt-injection/) limits what the model can then do, and the
  [detections](../detections/) look for it.
- **An attacker who asks for something the user may do.** Alice's session can
  open tickets and reset Alice's password, whoever is asking.
- **A person who approves without reading.** The lock file records that someone
  approved a definition. It has no way to tell whether they read it.
- **A server running on your own computer.** Starting one runs its code as you.
  This server is reached over HTTP, and nothing here covers that case.
