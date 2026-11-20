---
title: Agent desktop disconnects - WebSocket close code 1006
services: [agent-ws]
tags: [websocket, atmosphere, 1006, disconnect, agent desktop, proxy]
---
# Agent desktop disconnects (WebSocket 1006)

## Symptoms
- `agent-ws` logs `Atmosphere broadcaster closed unexpectedly ... code=1006`.
- Agents drop out of "Ready" state; heartbeat-missed warnings precede the disconnect.

## Common root causes
- Corporate proxy/firewall idle timeout shorter than the heartbeat interval.
- Load balancer idle timeout; client network instability (VPN, Wi-Fi).

## Checks
- Are disconnects concentrated in one tenant (customer network) or all tenants (platform)?
- Heartbeat-missed warnings just before 1006 point at network idle timeouts.

## Fix
- Customer: raise proxy idle timeout / allowlist the WebSocket host.
- Platform: shorten heartbeat interval below the lowest common idle timeout.
