# MCP server security

One help-desk MCP server, written twice: once with common mistakes and once
without. The same 11 attacks run against both. All 11 work on the weak one, and
none on the hardened one.

```mermaid
graph LR
  A["App and model"] -->|"1 call and token"| B["Who and how often"]
  B -->|"2 known user"| C["One clear request"]
  C -->|"3 tool and arguments"| D["Scope, tool gate, log"]
  D -->|"4 swapped token"| F["Ticket system"]
  F -->|"5 kept fields only"| A
  G["Lock file"] -->|"6 reviewed tools only"| A
```

Key: 1 to 4 is the way in, and 5 is the way back. Any step can stop the request.
The lock file (6) is in the app, because the server may be the attacker.

The [threat model](THREAT-MODEL.md) has the reasoning, the framework mapping and
the specification's own requirements, each with the test that checks it.

## What this shows

| Threat | On the weak server | What stops it | If you remove it |
| --- | --- | --- | --- |
| Tool poisoning | A user names a ticket queue with an instruction, and every user's model reads it | Fixed definitions, and [a lock file](tool_pins.py) in the app | `test_a_poisoned_definition_is_stopped_twice` fails |
| Rug pull | A server changes its tool the day after approval | A digest of the whole definition | `test_any_change_at_all_withholds_the_tool` fails |
| Confused deputy | Alice resets Bob's password with the server's administrator account | [The user's own rights](hardened_server.py), and the shared [tool gate](../prompt-injection/) | `test_arguments_are_checked_before_anything_runs` fails |
| Confused deputy, in OAuth | A program Bob never approved gets Bob's access | [A question for each program](oauth_proxy.py), asked first | `test_a_yes_is_remembered_for_that_program_and_person_only` fails |
| Token passthrough | A lunch app's token reads Bob's tickets | The token must name this server, and goes no further | `test_the_callers_token_goes_no_further` fails |
| Excessive scopes | A stolen token from a reading client resets a password | One scope for each tool | `test_a_broad_scope_is_not_read_as_every_scope` fails |

Two more came from the specification and from building it: headers that say one
thing while the body says another, and a reset link handed to the model.

The tests need the weak server. Each attack must succeed there first, or its
failure on the hardened server would mean nothing. The honest version of each
request must work on both.

For each call, the server trades the caller's token for a new one. The new token
is good for one service and one scope, and names both the user and the server.
The ticket system then applies the user's own rights, and its log shows both.

Both servers follow the current specification, 2026-07-28, which dropped sessions and
puts the version and the method in the headers of every request. The official Python SDK connects to
both servers, lists the tools and calls them.

## Verify it in 5 minutes

From the root of the repository, with Python 3.11 or later. No key, no network
and nothing to install except pytest.

```bash
# 1. Every attack, on both servers, and what each one got.
python ai-security/mcp/attacks.py

# 2. Run the tests.
python -m pytest ai-security/mcp -q     # 207 tests, and 7 more with the SDK

# 3. The official client against both servers.
pip install mcp==2.3.0
python -m pytest ai-security/mcp/test_mcp_sdk.py -q
```

The first command prints this for each attack:

```text
T4 token passthrough: A token Bob gave to a lunch-menu app is sent to the help desk.
   weak      {"ticket_id":"T-1002","owner":"bob","title":"Badge lost","body":"Reported to security."}
   hardened  nothing
```

Then break something. In `hardened_server.py`, change
`if self._resource not in meant_for:` to `if False:` and run both again.

To see a rug pull from the reviewer's side, change one word in
`helpdesk_tools.py` and run:

```bash
python ai-security/mcp/helpdesk_tools.py > listing.json
python ai-security/mcp/tool_pins.py helpdesk listing.json
```

It exits with 1 and prints the changed definition, with any invisible character
written as a code. `attacks.py --serve hardened` starts a server for your own
client, on this machine only.

## The same controls in Azure

This is a comparison from Microsoft's documentation, read on 23 December 2026. I
have not run these services against this code.

| Here | In Azure | Difference to know about |
| --- | --- | --- |
| The token must name this server | API Management in front of the server, with [`validate-azure-ad-token`](https://learn.microsoft.com/en-us/azure/api-management/validate-azure-ad-token-policy) | The audience check is an optional setting. The example in the [MCP guide](https://learn.microsoft.com/en-us/azure/api-management/secure-mcp-servers) checks the client application and leaves the audience out |
| The token is swapped | Microsoft Entra's [on-behalf-of flow](https://learn.microsoft.com/en-us/entra/identity-platform/v2-oauth2-on-behalf-of-flow) gives a middle service a new token for the same user | The MCP guide also shows how to forward the caller's `Authorization` header. The MCP specification forbids that when the token was made for the MCP server |
| One scope for each tool | Scopes on the app registration, and a policy that reads them | Matching a tool to its scope is yours to write |
| Tool definitions are pinned | I did not find an equivalent in the pages I read | Keep the lock file with the app |

## Limits

- This is a reference to read and run. It has no TLS, listens on
  this machine only, and keeps its limits in memory.
- The identity server is a stand-in. It answers "what is this token good for?"
  when asked (RFC 7662). Many real ones issue signed tokens, and then the
  signature and issuer need checking too. Use a maintained library for that.
- The OAuth proxy is a model of the steps, with no network. The order of the
  steps is what it tests. A real one also needs cookie settings and TLS.
- A digest shows that a definition changed. It cannot show that a tool started
  behaving differently behind the same words.
- Text in a ticket still reaches the model as it was written.
- Requests with no token are refused and logged, but not slowed down.
- A reset runs without a second approval, because it only ever sends the user
  their own link. The [gateway](../gateway/) shows approval of a single call.
- It covers tools over HTTP. Resources, prompts and servers that run on your own
  computer are not here.

Built with an AI coding assistant. The commands above are how to check the
result without taking anyone's word for it.
