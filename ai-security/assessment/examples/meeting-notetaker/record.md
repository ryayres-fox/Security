# Decision record: Meeting note-taker found in use

**BLOCK** · high risk · assessed 2026-12-22 · review by 2027-03-22

It may not run. Each reason says what would lift it.

Owner: none named. Purpose: Joins calls, records them and mails a summary. Found in the sign-in logs of 14 people.

## Why it is blocked

- Nobody is accountable for it. Name an owner.
- The vendor may train on confidential data. Get terms and a setting that forbid it.
- Confidential data would go to a service nobody can identify. Use a reviewed one.

Answered "unknown", counted as the riskiest answer: trains_on_data, off_switch, multi_tenant.

## Open controls

| Control | Owner | What is missing |
| --- | --- | --- |
| AI-01 Named owner and inventory entry | Use-case owner | no evidence given |
| AI-02 Vendor and model reviewed | Third-party risk | no evidence given |
| AI-03 Model version pinned | Platform engineering | no evidence given |
| AI-05 Unknown tools denied | Platform engineering | no evidence given |
| AI-06 Tool calls authorized as the user | Identity team | no evidence given |
| AI-08 Outbound destinations allowlisted | Platform engineering | no evidence given |
| AI-09 Retrieval limited before ranking | Platform engineering | no evidence given |
| AI-13 Limits on use per identity | Platform engineering | no evidence given |
| AI-14 Tool calls and decisions logged for the SOC | SOC | no evidence given |
| AI-16 Red-team cases run before release and after change | AI security | no evidence given |
| AI-18 Answers show their source and their limits | Use-case owner | no evidence given |
