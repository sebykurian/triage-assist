---
title: Reports time out - HikariCP connection pool exhausted
services: [report-svc]
tags: [database, hikari, connection pool, timeout, postgres, oracle]
---
# Reports time out: connection pool exhausted

## Symptoms
- `report-svc` logs `HikariPool-1 - Connection is not available, request timed out`.

## Common root causes
- Long-running report queries holding connections; missing indexes after a data growth spike.
- Connection leaks (connections not closed on an error path).
- Pool size far below concurrent report demand.

## Checks
- Count timeouts per tenant; a single large tenant usually points to a heavy query.
- Database side: active sessions and longest-running queries for the service user.

## Fix
- Kill/optimize the heavy query, add index, cap report concurrency per tenant, fix leaks.
