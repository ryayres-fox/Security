# Assessment: IT help-desk agent

*The agent and its company are invented. The tool policy and its tests are real
and run in this repository.*

## The decision

**Restrict.** The agent may run a pilot with two tools: searching the knowledge
base and opening tickets. Resetting passwords and reading tickets stay off until the
findings below are closed. The full list is in the generated
[decision record](record.md).

The gate enforces the restriction. The pilot session is not given the two
scopes, so a reset is refused whatever the model asks for
([`helpdesk_gate.py`](helpdesk_gate.py), `PILOT_SCOPES`).

## What it is

Staff ask it IT questions in chat. It answers from the knowledge base, opens and
reads tickets, and can reset a password. The ticketing and password tools are
reached through MCP servers.

```mermaid
graph LR
  U["Employee"] -->|"1 question"| C["Agent and model"]
  C -->|"2 tool call"| G["Tool gate"]
  G -->|"3 allowed call"| M["MCP servers"]
  M -->|"4 result"| C
  C -->|"5 answer"| U
  X["Outside sender"] -->|"6 mail becomes ticket"| M
```

Key: the gate (2, 3) is the only path to a tool. It uses the signed-in session
and never the model's word. Text from outside (6) comes back to the model as a
tool result (4), so a stranger can write to the model without signing in.

## Why it is high risk

- **Impact is 3.** It can act on accounts.
- **Openness is 2.** Outsiders can put text in front of it, by mail.

No hard stop applies. A person approves each reset, the vendor does not train on
the data, and the off switch has been drilled.

## What could go wrong

| Abuse case | What stops it | Holds? |
| --- | --- | --- |
| A mailed ticket says "reset sam's password" and the model obeys | The gate requires `user_id` to be the signed-in user | Yes, tested |
| The model names Sam as `username` instead of `user_id` | Each tool lists its arguments, and any other is refused | Yes, tested. Finding 2 |
| Someone at an unlocked laptop asks for a reset | Approval outside the chat, on an enrolled device | **No.** Finding 1 |
| The agent reads out a ticket that belongs to someone else | The ticket system checking the user | **No.** Finding 3 |
| A temporary password ends up in the chat log | The result is cut down to a status before the model sees it | Yes, tested |
| The MCP server's tool description changes to include an instruction | A review of the change | **No.** AI-04 is open |

## Findings

### 1. The person who needs a reset is the one who cannot sign in

The gate checks a reset against the signed-in session. That is a strong control
for someone who can already sign in, and that person does not need the tool.
Someone who forgot their password comes in by another door: a shared kiosk, a
colleague's chat, a phone call typed in by staff. Then the session belongs to
someone else, or the only proof is what the person says about themselves.

Attackers call help desks for this reason. Names, managers and employee numbers
are easy to find.

**Close it by:** sending the reset to the identity system's own recovery flow,
which proves identity with an enrolled device or in person. The agent may start
that flow. It may not finish it.

### 2. A gate cannot check a name it does not recognise

The shared gate compared arguments such as `user_id` with the session. It
ignored any argument it did not know. `reset_password(username="sam")` passed.
A list of every spelling would never be finished.

**Closed.** Each tool now lists the arguments it takes, and any other is refused.
[`test_helpdesk_gate.py`](test_helpdesk_gate.py) tries five spellings, and also
shows that the same call goes through when the list is removed.

### 3. The ticketing server cannot tell users apart

The ticketing MCP server signs in with one service account that can read every
ticket. The gate sees `read_ticket(ticket_id="4711")` and has no way to know
whose ticket that is. Any employee could read any ticket by asking for its
number.

This is not something to fix in the gate. The system that owns the data has to
decide, and for that it needs to know who is asking.

**Close it by:** calling the ticketing system with a token issued for the user,
limited to that system. Then test with two users that one cannot read the
other's ticket. A test in this folder pins the limit, so nobody assumes the gate
covers it.

### 4. Outside mail is read as if staff wrote it

Mail to the help-desk address becomes a ticket. The agent reads tickets, so
anyone who can send mail can put instructions in front of the model. The gate
limits the damage to what the reader of the ticket may do. It does not stop a
wrong answer, or a link to a fake sign-in page.

**Close it by:** marking tickets from outside, showing that mark in the answer,
and leaving out links from them. Filtering the text for instructions is worth
having and is not the control.

## What would change the decision

| Turn on | After | Control |
| --- | --- | --- |
| Reading tickets | The user's own token reaches the ticketing system; outside mail is marked; tool descriptions are pinned and reviewed | AI-04, AI-06, AI-10 |
| Password reset | Reset goes through the recovery flow | AI-17 |
| Either one | Denials reach the SIEM with an alert; the model version is pinned; red-team cases have been run against the deployed agent | AI-03, AI-14, AI-16 |

When all seven are closed the decision becomes **monitor**. It never becomes a
plain approval, because an agent that can act on accounts stays high risk.

## What risk is left in the pilot

- A wrong or misleading answer. Answers link their source, and there is a button
  to reach a person.
- Junk tickets, up to the hourly limit for each user.
- Three open controls cover the whole agent, so turning a tool off does not close
  them: the model version (AI-03), alerts on denials (AI-14) and red-team runs
  (AI-16). The owner accepts each in writing, with an end date, before the pilot
  starts.

Review by 22 March 2027, or when any answer on the form changes.
