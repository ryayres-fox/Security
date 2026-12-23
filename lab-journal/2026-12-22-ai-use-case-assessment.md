# Deciding whether an AI system may run, and a password reset the gate let through

| | |
| --- | --- |
| **Time** | 1 hour, 22 December 2026 |
| **CISSP domains** | 1 Security and Risk Management · 5 Identity and Access Management · 6 Security Assessment and Testing · 8 Software Development Security |
| **At the start** | Two tested AI controls: a [tool gate](../ai-security/prompt-injection/) and [tenant isolation](../ai-security/tenant-isolation/). Nothing that says which systems need them. |

The two controls answer "does this hold?" They do not answer the question that
comes first: may this system run at all, and with which controls? This entry
builds the [kit that answers it](../ai-security/assessment/) and tries it on an
invented help-desk agent that can reset passwords.

## Check the frameworks before citing them

I planned to map every control to the OWASP Top 10 for LLM Applications, 2025
edition. Reading the publisher's pages first changed that:

- OWASP released a 2026 edition in August, and it renumbers the list. LLM06 was
  Excessive Agency. It is now Unbounded Consumption.
- The MITRE ATLAS file most guides link to says in its first line that it is
  deprecated. The current data is in another folder.
- NIST has a draft successor to the AI RMF, open for comment until February.
  Version 1.0 is still the final one.

So every identifier in the catalog carries its edition, and a check refuses any
the publisher did not issue. `LLM03` with no year fails.

## Worst answer, not average

The rubric takes the worst answer on two axes: what the system could damage, and
how easily that could happen. An average would let four safe answers hide the one
that matters. A test tries every combination of the five risk questions and
raises each answer one step. The decision never gets softer.

## The reset the gate let through

The gate compares arguments such as `user_id` with the signed-in session. For the
help-desk agent I asked what happens when the model names the person some other
way, with an approval in hand:

```text
reset_password(user_id="sam")     refused: subject-mismatch
reset_password(username="sam")    allowed
```

The rule can only check names it knows. The fix is to list what each tool takes
and refuse anything else. The tests now try five other spellings. One more shows
the call going through when the list is taken away.

## What code could not fix

Two findings are not the gate's to solve.

- **The person who needs a reset is the one who cannot sign in.** The gate trusts
  the session, and in this case the session proves little. The reset belongs in
  the identity system's own recovery flow.
- **The ticketing server uses one account for everyone.** The gate sees a ticket
  number and cannot tell whose it is. The system that owns the tickets has to
  check, and it needs the user's own token to do that.

## Checking that the tests can fail

I removed 23 rules one at a time from a copy: each hard stop, the worst-answer
rule, the evidence rules, the catalog checks and the gate's new rules. Each time
at least one test failed.

## Next

The catalog has 11 controls tested only by a written procedure. Two of them,
limits on use and logs for the SOC, need something in front of the model that
sees every request. That is the next piece: a small gateway.
