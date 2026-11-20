---
title: SSO login fails with OIDC invalid_grant
services: [auth-svc]
tags: [sso, oidc, okta, azure-ad, invalid_grant, login]
---
# SSO login fails with OIDC `invalid_grant`

## Symptoms
- Users bounce back to the login page after authenticating at the IdP.
- `auth-svc` logs: `OIDC token exchange failed ... error=invalid_grant`.

## Common root causes
1. **Authorization code reused or expired.** Codes are single-use and short-lived (often 60s).
   Double-submits, browser back-button, or a load balancer retrying the callback cause reuse.
2. **Clock skew** between the SP and the IdP greater than the allowed leeway.
3. **redirect_uri mismatch** between the authorize request and the token request.
4. **PKCE verifier mismatch** when the session that started the flow is not the one finishing it
   (sticky sessions missing).

## Checks
- Decode the ID token or error payload (`decode_jwt` tool) and compare `iat`/`exp` with server time.
- Count failures per tenant (`summarize_errors`). One tenant ⇒ config; all tenants ⇒ platform.
- Confirm the redirect URI registered at the IdP matches the SP config exactly (scheme, host, path).

## Fix
- Config issue: correct redirect URI / client settings with the customer's IdP admin.
- Platform issue: enable sticky sessions for the callback path; make the callback idempotent.
