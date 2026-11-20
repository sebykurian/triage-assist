# RCA writing guide

**Root cause:** one or two sentences a support lead could repeat on a call. Name the mechanism, not just the error.
Good: "The customer's IdP is issuing assertions for the old SP entity ID after our metadata change."
Weak: "SAML errors."

**Evidence:** 3-5 bullets. Each one is a fact with a number or a quote: counts, tenant share, first-seen time,
one representative log line, and the runbook check it satisfies.

**Next steps:** split into *Customer action* and *Platform action*. Each has an owner and is verifiable.

**Customer summary:** 2-4 sentences, plain language: what happened, impact, what we did or need from them,
when the next update comes. No trace IDs, internal hostnames, stack traces or blame.
