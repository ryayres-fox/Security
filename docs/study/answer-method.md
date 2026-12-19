# Answering a technical question one level down

Answer in five parts, in this order: the **decision**, the **mechanism**
under it, the **proof** that it works, the **tradeoff** it costs, and one
**example** of doing it. Spoken, that takes 60 to 90 seconds. Every guide in
this folder is written so you can answer its question this way.

## The shape

| Part | What it answers | What it sounds like |
| --- | --- | --- |
| Decision | What would you do? | "I'd log every exec at the API server and alert on it." |
| Mechanism | How does it work, one level below the product name? | the field, the flag, the API call, the order the rules run in |
| Proof | How do you know it works? | a test that failed before the fix, an alert that fired on a drill |
| Tradeoff | What does it cost, and when would you choose otherwise? | storage, noise, latency, a blind spot you accept |
| Example | When did you do it, and what happened? | one specific time, failures included |

An interviewer can stop you after any part and ask "why?". The shape
gives you a place to go next instead of repeating the decision louder.

## One level down

The product name or the principle is level zero. Everyone can say it.
One level down is the part that only someone who has done it can say:

| Level zero | One level down |
| --- | --- |
| "We follow least privilege." | "The service account has a Role with `get`, `list` and `watch` on pods in one namespace. I checked it with `kubectl auth can-i --as=system:serviceaccount:dev:reader`." |
| "We audit the cluster." | "The audit policy's first matching rule sets the level, so the rule for `pods/exec` has to sit above the rule that drops reads." |
| "We scan every build." | "A scanner that exits 0 and writes no report is an error, because a clean run still writes an empty report." |

You do not need to go two levels down on everything. Go one level down
first, then let the follow-up questions decide where to go deeper.

## A worked example

**Question:** "How would you know if someone ran `kubectl exec` into a
production pod?"

A level-zero answer: "Turn on audit logging and send it to the SIEM." It
is true, and it does not show that you have done it.

The five-part answer:

- **Decision.** Record every exec, attach and port-forward in the API
  server's audit log, ship those records to the SIEM, and alert once per
  user on each one.
- **Mechanism.** The audit policy is a list of rules, and the first rule
  that matches an event sets its level. Since Kubernetes 1.31, kubectl
  streams exec over WebSockets, and a WebSocket handshake is an HTTP GET,
  so the API server records the exec with the verb `get`. A common policy
  starts by dropping `get`, `list` and `watch` as read-only noise, and
  that first rule drops every exec. The fix is a rule above it for
  `pods/exec`, `pods/attach` and `pods/portforward` at level `Metadata`.
- **Proof.** I ran a drill: one allowed exec as an admin and one refused
  exec by a service account with no rights. Both records reached the SIEM,
  each with the user, the response code (101 allowed, 403 refused) and the
  command, and the alert fired once per user.
- **Tradeoff.** `Metadata` keeps the request URI, which carries the
  command, but never the session's input or output. Recording the session
  would need a different tool. The API server reads its audit policy only
  when it starts, so changing the policy means a restart.
- **Example.** I found the gap in my own lab. The exec worked, and the
  audit log had no record of it, because the policy's first rule filed it
  as a read. The [lab journal entry](../../lab-journal/2026-11-03-k8s-supply-chain-pipeline.md)
  has the records and the search.

Then expect the follow-ups, about three deep:

1. *Why `Metadata` and not `RequestResponse`?* An exec's response body is
   a stream; the useful facts (who, which pod, which command, allowed or
   not) are all in the metadata and the URI.
2. *What breaks?* A refused `kubectl exec` usually stops at its first
   step: kubectl reads the pod, that read is refused, and the policy drops
   reads. So a caller with no rights at all leaves only denied `get`s.
3. *How would you know the alert still works next month?* Run the drill
   on a schedule and alert when the drill's own record does not arrive.

## The habit: "could this check have failed?"

Every proof in an answer should survive one question: could this check
have reported a failure? A check that cannot fail proves nothing, and it
looks the same as one that passed.

Two cases where it could not fail:

- A scanner exited 0 and wrote nothing. The tool showed "ok, 0
  finding(s)". The scanner had not looked at anything, and the result read
  as clean. The fix was to treat "no report at all" as an error, because a
  clean run of that scanner still writes an empty report.
- A policy set loaded zero checks, so every scan passed. The case is
  written up as the first entry in
  [Controls that fail silently](../silent-failure-patterns.md).

The test for any control: plant a violation, watch the check fail, then
remove the plant. In an answer it sounds like: "I planted a privileged pod
and watched admission refuse it before I trusted the policy."

## Saying where your experience ends

There are three kinds of experience, and an interviewer can tell them
apart within two follow-up questions:

| You have | Say |
| --- | --- |
| Done it where it mattered, with real users | "I ran this for..." and the scale |
| Done it in a lab | "I built this in a lab on..." and what the lab does not have |
| Read about it | "I haven't run this. From the documentation..." |

Saying which one it is costs you nothing. Being caught claiming the first
when it was the third costs you the rest of the interview.

A gap script, to fill in for your own gaps:

> I've done **[the thing]** in **[where: production, a lab, a course]**,
> at **[scale: one node, ten services, one account]**. I haven't run it
> on **[the environment they asked about]**. The first thing I'd check
> there is **[one specific difference]**, because **[why it could change
> the answer]**.

Filled in from the example above:

> I've set up the exec audit rule on a single-node `kind` cluster and
> drilled it, allowed and refused. I haven't run it on a managed
> control plane. The first thing I'd check there is whether the managed
> audit log records a WebSocket exec at all, because in my lab the
> default-looking policy filed it as a read and dropped it.

## A proof map

Before an interview, list what you plan to claim and what backs each
claim. A gap you have written down beforehand is easier to admit than
one you find halfway through an answer.

| Claim | Where you did it | Evidence someone can open | What it does not prove | Next step to close the gap |
| --- | --- | --- | --- | --- |
| I can detect `kubectl exec` from the audit log | lab, single-node `kind` | journal entry with the raw records and the alert | that a managed cluster's audit log records it | repeat the drill on a managed cluster's free tier |
| | | | | |
| | | | | |
| | | | | |

The "what it does not prove" column is the one to fill in honestly. It
is also where most of the follow-up questions will come from.

## Scoring a practice answer

Record yourself answering, then score each part from 1 to 5:

| Score | Mechanism accuracy | Specificity | Tradeoffs | Verification | Example |
| --- | --- | --- | --- | --- | --- |
| 1 | wrong, or only the product name | no field, flag or API named | none | none | none |
| 3 | right, one level down | names the setting | names a cost | says how it was checked | a real case, told vaguely |
| 5 | right, and survives "why?" twice | names the setting and its value | names the cost and when to choose otherwise | a check that was seen to fail first | a real case with what went wrong |

An answer that scores 3 on all five usually beats one that scores 5 on
mechanism and 1 on everything else.

## Try it

1. Pick a control you have set up yourself, in a lab or anywhere else.
2. Write its five parts in one line each.
3. Write the three follow-ups you would least like to be asked: "why?",
   "what breaks?", "how would you know?". Answer them.
4. Fill one row of the proof map for it.
5. Say the answer out loud with a timer. Over 90 seconds means a part is
   carrying detail that belongs in a follow-up.

## Sources

- Kubernetes, [Auditing](https://kubernetes.io/docs/tasks/debug/debug-cluster/audit/):
  the four audit levels, "the first matching rule sets the audit level of
  the event", and the `--audit-policy-file` flag. Checked 2026-12-19.
- Kubernetes blog, [Kubernetes 1.31: Streaming Transitions from SPDY to WebSockets](https://kubernetes.io/blog/2024/08/20/websockets-transition/):
  "In Kubernetes 1.31, by default kubectl now uses the WebSocket protocol
  instead of SPDY for streaming." Checked 2026-12-19.
- IETF, [RFC 6455 section 4.1](https://www.rfc-editor.org/rfc/rfc6455#section-4.1):
  the opening handshake "MUST be a valid HTTP request", and "the method of
  the request MUST be GET". Checked 2026-12-19.
- This repository's lab journal,
  [the exec audit gap](../../lab-journal/2026-11-03-k8s-supply-chain-pipeline.md):
  the verb `get` with code 101 for an allowed exec, and the drill's
  records, measured on kubectl 1.37.
