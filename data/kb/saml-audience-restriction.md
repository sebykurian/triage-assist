---
title: SAML assertion rejected - AudienceRestriction
services: [auth-svc]
tags: [sso, saml, audience, entityid, metadata]
---
# SAML assertion rejected: `AudienceRestriction`

## Symptoms
- `auth-svc` logs `SAML assertion rejected ... reason=AudienceRestriction expected=X actual=Y`.

## Root cause
The IdP is issuing assertions for an old or wrong SP Entity ID. Usually happens after an SP
metadata change (new entity ID, new environment) that the customer's IdP admin has not applied.

## Checks
- Compare `expected` vs `actual` in the log line.
- Confirm which SP metadata the customer imported and when.

## Fix
- Send the customer the current SP metadata; ask the IdP admin to update the Audience URI / SP
  Entity ID. No platform change needed.
