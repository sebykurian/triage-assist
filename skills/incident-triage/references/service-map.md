# Symptom → service map

| Customer says | Service | Regex to start with |
|---|---|---|
| "Can't log in", "redirected back to login", "SSO broken" | `auth-svc` | `invalid_grant\|SAML\|AudienceRestriction` |
| "Script panel blank", "script not loading" | `dialer-svc`, `script-engine` | `gRPC\|UNAVAILABLE` |
| "Error banner after pushing a script/URL" | `script-engine` | `already deleted\|concurrent` |
| "Reports time out", "report never finishes" | `report-svc` | `HikariPool\|timed out` |
| "Agents keep dropping", "kicked out of Ready" | `agent-ws` | `1006\|heartbeat` |
| "Calls not dialing", "low connect rate" | `dialer-svc` | `lines-per-agent\|campaign` |

Tenants in the sample data: `acme-collections`, `northwind-health`, `contoso-bank`, `fabrikam-retail`.
