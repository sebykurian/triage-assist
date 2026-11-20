---
title: script-engine DELETE fails - row already deleted (race condition)
services: [script-engine]
tags: [race condition, concurrency, delete, idempotency, script]
---
# script-engine DELETE fails: "row already deleted by concurrent request"

## Symptoms
- `script-engine` logs `DELETE script_url id=... failed: row already deleted by concurrent request`.
- Agent banner shows a script error even though the end state is correct.

## Root cause
Two requests (often a UI double-click plus an automated push) delete the same row concurrently.
The second request treats "not found" as a failure.

## Fix
- Make DELETE idempotent: "already deleted" ⇒ success (HTTP 204), not an error.
- Debounce the UI action; add optimistic locking (version column) for updates.
