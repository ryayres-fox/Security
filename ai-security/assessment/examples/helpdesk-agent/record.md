# Decision record: IT help-desk agent

**RESTRICT** · high risk · assessed 2026-12-22 · review by 2027-03-22

It may run only with the parts that depend on an open control turned off. An open control that covers the whole system must be accepted in writing, with an end date, before any of it runs.

Owner: Head of IT support. Purpose: Answer IT questions from the knowledge base, open and read tickets, and reset a person's own password.

## Open controls

| Control | Owner | What is missing |
| --- | --- | --- |
| AI-03 Model version pinned | Platform engineering | The configuration names an alias, so the version can change without notice. |
| AI-04 Tools and MCP servers allowlisted and pinned | Platform engineering | The ticketing MCP server is loaded at its latest version. Nobody reviews a changed tool description. |
| AI-06 Tool calls authorized as the user | Identity team | The gate holds (examples/helpdesk-agent/test_helpdesk_gate.py), but the ticketing server uses one shared service account, so it cannot tell whose ticket is being read. Finding 3. |
| AI-10 Knowledge sources have controlled writers | Data owner | Mail from outside the company becomes a ticket, and the agent reads it as if staff had written it. Finding 4. |
| AI-14 Tool calls and decisions logged for the SOC | SOC | Tool calls are logged. Denials are not sent to the SIEM, so there is nothing to alert on. |
| AI-16 Red-team cases run before release and after change | AI security | The corpus passes against the gate. It has not been run against the agent as deployed. |
| AI-17 Identity proved outside the conversation | Identity team | A person who forgot their password cannot sign in, so the chat has only their word for who they are. Finding 1. |

## Controls with evidence

| Control | Status | Evidence |
| --- | --- | --- |
| AI-01 Named owner and inventory entry | met | Inventory entry 2026-041 (invented) |
| AI-02 Vendor and model reviewed | met | Signed data terms and a dated copy of the retention setting (invented) |
| AI-05 Unknown tools denied | met | ai-security/prompt-injection/test_injection_corpus.py, case PI-008 |
| AI-07 Human approval bound to the exact action | met | examples/helpdesk-agent/test_helpdesk_gate.py; the approval page shows the account and the action (invented) |
| AI-08 Outbound destinations allowlisted | met | No tool takes an address: every argument is listed in helpdesk_gate.py, and an unlisted one is refused. The chat page loads no remote images (invented) |
| AI-09 Retrieval limited before ranking | met | The knowledge base search runs with the user's own groups; a test user outside HR gets no HR article (invented) |
| AI-11 No secrets in the model's context | met | examples/helpdesk-agent/test_helpdesk_gate.py, test_a_reset_result_carries_no_secret |
| AI-12 Output handled as untrusted input | met | Ticket text is escaped by the ticket page; checked with a script tag and a remote image (invented) |
| AI-13 Limits on use per identity | met | 40 requests an hour for each user, tried with two users (invented) |
| AI-15 Off switch that has been used | met | Drill on 2026-12-10: agent identity disabled, last tool call refused after 6 minutes (invented) |
| AI-18 Answers show their source and their limits | met | Answers link the article, and every page has a button to reach a person (invented) |
