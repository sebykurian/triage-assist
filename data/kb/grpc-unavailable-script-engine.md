---
title: Dialer gRPC UNAVAILABLE calling script-engine
services: [dialer-svc, script-engine]
tags: [grpc, unavailable, deadline, dialer, script-engine, timeout]
---
# Dialer → script-engine gRPC `UNAVAILABLE`

## Symptoms
- `dialer-svc` logs `gRPC call to script-engine failed status=UNAVAILABLE`.
- Agents see blank or stale script panels during calls.

## Common root causes
1. script-engine pods restarting (OOM, failed health checks) — check deploy and restart events.
2. Connection churn: client not reusing channels; DNS changes after a rollout.
3. Deadlines set too low for large scripts under load.

## Checks
- `summarize_errors(service="dialer-svc")` — is it concentrated on one tenant/campaign?
- Correlate the first error timestamp with deploy events.
- Look for script-engine errors in the same window (`search_logs(service="script-engine")`).

## Fix
- Roll back or scale script-engine; add retry with backoff for idempotent calls; reuse channels.
