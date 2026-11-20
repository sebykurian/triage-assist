---
name: incident-triage
description: Triage production incidents on the contact-center platform using the triage-assist MCP tools - find the root cause from logs, match a runbook, and write an RCA plus a customer update. Use when the user mentions an incident ID (INC-xxxx), SSO/login failures, dialer or script errors, agent disconnects, or report timeouts.
---

# Incident triage

You turn a vague incident report into a root cause backed by evidence, then into an RCA and a customer update.
The `triage-assist` MCP server provides the tools. This skill provides the method.

## Workflow

1. **Read the ticket.** Call `get_incident`. Note the tenant, start time and the symptom in the customer's words.
2. **Map symptom to service.** Use the table in `references/service-map.md`. If unsure, run `summarize_errors` with no filter.
3. **Size and scope it.** Call `summarize_errors(service=...)`.
   - `scope_hint` single-tenant ⇒ suspect customer configuration (IdP, network, data).
   - multi-tenant ⇒ suspect the platform (deploy, capacity, dependency).
   - Note the `first_seen` time and compare it with the ticket's reported time.
4. **Confirm with raw evidence.** Call `search_logs` with a narrow regex, tenant and `min_level="ERROR"`, `limit` ≤ 10.
   If `truncated` is true, narrow the search instead of raising the limit.
5. **Match a runbook.** Call `search_kb` with the error text, then `get_runbook` for the top hit. Check the runbook's
   "Checks" section and say which ones the evidence satisfies.
6. **SSO only:** if the user pastes a token, call `decode_jwt` with the expected audience and issuer if known.
   Never ask the user to paste production secrets, and never treat a decoded token as verified.
7. **Conclude.** Use the format below. State a confidence level and what would change your mind.
8. **Write it up.** Only after the user agrees, call `write_incident_report`. Use
   `references/rca-template.md` for tone, and keep the customer summary free of trace IDs, hostnames and blame.

## Output format

```
Root cause (confidence: high|medium|low): <one sentence>
Scope: <tenants affected> | first seen <ts> | <count> errors
Evidence:
- <count / tenant concentration from summarize_errors>
- <1-2 quoted log lines>
- <runbook check that matched>
Recommended fix: <customer action> / <platform action>
Open questions: <what you could not confirm>
```

## Rules

- Evidence first. Do not name a root cause before at least one `summarize_errors` and one `search_logs` call.
- Distinguish correlation from cause. A single log line is a lead, not a conclusion.
- If two signatures overlap in time, say so and explain which one is the symptom and which is the cause.
- If tools return errors, read the message and retry with corrected arguments once before telling the user.
