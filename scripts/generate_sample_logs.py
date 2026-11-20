"""Generate deterministic, fictional contact-center platform logs for the demo.

All services, tenants and users are invented. Re-run to regenerate data/logs/platform.log:

    python scripts/generate_sample_logs.py
"""

from __future__ import annotations

import random
from datetime import datetime, timedelta
from pathlib import Path

SEED = 42
START = datetime(2026, 11, 18, 8, 0, 0)
OUT = Path(__file__).resolve().parent.parent / "data" / "logs" / "platform.log"

TENANTS = ["acme-collections", "northwind-health", "contoso-bank", "fabrikam-retail"]

# (level, service, message template, weight). {n} = number, {id} = id, {t} = tenant
EVENTS = [
    ("INFO", "dialer-svc", "campaign={id} tenant={t} dialed batch size={n}", 30),
    ("INFO", "agent-ws", "agent={id} tenant={t} websocket connected", 20),
    ("INFO", "auth-svc", "login ok user={id} tenant={t} method=oidc", 15),
    ("INFO", "report-svc", "report={id} tenant={t} generated rows={n}", 8),
    ("WARN", "dialer-svc", "campaign={id} tenant={t} lines-per-agent={n} below target", 4),
    ("WARN", "agent-ws", "agent={id} tenant={t} heartbeat missed count={n}", 4),
    # --- incident signatures -------------------------------------------------
    ("ERROR", "auth-svc", "OIDC token exchange failed tenant={t} error=invalid_grant "
     "detail=\"authorization code expired or already used\" user={id}", 3),
    ("ERROR", "auth-svc", "SAML assertion rejected tenant={t} reason=AudienceRestriction "
     "expected=urn:example:sp actual=urn:example:sp-old user={id}", 2),
    ("ERROR", "dialer-svc", "gRPC call to script-engine failed status=UNAVAILABLE "
     "deadline={n}ms campaign={id} tenant={t}", 3),
    ("ERROR", "report-svc", "HikariPool-1 - Connection is not available, request timed out "
     "after {n}ms tenant={t}", 2),
    ("ERROR", "script-engine", "DELETE script_url id={id} failed: row already deleted by "
     "concurrent request tenant={t}", 2),
    ("ERROR", "agent-ws", "Atmosphere broadcaster closed unexpectedly agent={id} tenant={t} "
     "code=1006", 2),
]


def main() -> None:
    rng = random.Random(SEED)
    weights = [e[3] for e in EVENTS]
    ts = START
    lines = []
    for _ in range(1500):
        ts += timedelta(seconds=rng.randint(1, 20))
        level, service, tmpl, _w = rng.choices(EVENTS, weights=weights, k=1)[0]
        tenant = rng.choice(TENANTS)
        # Make the incident clusters realistic: SSO errors concentrate on one tenant.
        if "OIDC" in tmpl or "SAML" in tmpl:
            tenant = "contoso-bank" if rng.random() < 0.85 else tenant
        if "gRPC" in tmpl:
            tenant = "acme-collections" if rng.random() < 0.8 else tenant
        msg = tmpl.format(n=rng.randint(2, 5000), id=f"{rng.randint(10000, 99999)}", t=tenant)
        trace = f"{rng.getrandbits(64):016x}"
        lines.append(f"{ts.isoformat()}Z {level:<5} [{service}] trace={trace} {msg}")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"wrote {len(lines)} lines to {OUT}")


if __name__ == "__main__":
    main()
