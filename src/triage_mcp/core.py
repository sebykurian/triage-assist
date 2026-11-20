"""Pure, testable business logic. The MCP layer (server.py) is a thin wrapper around this.

Keeping logic out of the protocol layer is the main design habit interviewers look for:
you can unit-test it, reuse it from a CLI or a REST API, and swap the data source
(local files today, CloudWatch / Splunk / Jira tomorrow) without touching the MCP surface.
"""

from __future__ import annotations

import base64
import json
import math
import os
import re
from collections import Counter
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

DATA_DIR = Path(os.environ.get("TRIAGE_DATA_DIR", Path(__file__).resolve().parents[2] / "data"))
REPORTS_DIR = Path(os.environ.get("TRIAGE_REPORTS_DIR", DATA_DIR.parent / "reports"))

LOG_RE = re.compile(
    r"^(?P<ts>\S+)\s+(?P<level>[A-Z]+)\s+\[(?P<service>[^\]]+)\]\s+trace=(?P<trace>\S+)\s+(?P<msg>.*)$"
)
LEVELS = {"DEBUG": 10, "INFO": 20, "WARN": 30, "ERROR": 40}


# --------------------------------------------------------------------------- logs
@dataclass
class LogLine:
    ts: str
    level: str
    service: str
    trace: str
    message: str
    tenant: str | None


def _parse_ts(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def load_logs(path: Path | None = None) -> list[LogLine]:
    path = path or DATA_DIR / "logs" / "platform.log"
    out: list[LogLine] = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        m = LOG_RE.match(raw)
        if not m:
            continue
        tenant = re.search(r"tenant=(\S+)", m["msg"])
        out.append(
            LogLine(m["ts"], m["level"], m["service"], m["trace"], m["msg"], tenant[1] if tenant else None)
        )
    return out


def search_logs(
    query: str = "",
    service: str | None = None,
    tenant: str | None = None,
    min_level: str = "INFO",
    since: str | None = None,
    until: str | None = None,
    limit: int = 50,
) -> dict:
    """Filter log lines. `query` is a case-insensitive regex (falls back to substring)."""
    if min_level.upper() not in LEVELS:
        raise ValueError(f"min_level must be one of {sorted(LEVELS)}")
    limit = max(1, min(limit, 500))
    try:
        pattern = re.compile(query, re.IGNORECASE) if query else None
    except re.error:
        pattern = re.compile(re.escape(query), re.IGNORECASE)
    t0 = _parse_ts(since) if since else None
    t1 = _parse_ts(until) if until else None
    floor = LEVELS[min_level.upper()]

    matches = []
    for line in load_logs():
        if LEVELS.get(line.level, 0) < floor:
            continue
        if service and line.service != service:
            continue
        if tenant and line.tenant != tenant:
            continue
        ts = _parse_ts(line.ts)
        if (t0 and ts < t0) or (t1 and ts > t1):
            continue
        if pattern and not pattern.search(line.message):
            continue
        matches.append(line)
    return {
        "total_matches": len(matches),
        "returned": min(len(matches), limit),
        "truncated": len(matches) > limit,
        "lines": [asdict(m) for m in matches[:limit]],
    }


_NORMALIZERS = [
    (re.compile(r"\b(user|agent|campaign|report|id)=\d+"), r"\1=<id>"),
    (re.compile(r"tenant=\S+"), "tenant=<tenant>"),
    (re.compile(r"\b\d+ms\b"), "<n>ms"),
    (re.compile(r"=\d+\b"), "=<n>"),
]


def error_signature(message: str) -> str:
    """Collapse variable parts so identical failures group together."""
    sig = message
    for rx, repl in _NORMALIZERS:
        sig = rx.sub(repl, sig)
    return sig


def summarize_errors(service: str | None = None, min_level: str = "ERROR", top: int = 10) -> dict:
    """Group errors by normalized signature, with per-tenant counts and first/last seen."""
    if min_level.upper() not in LEVELS:
        raise ValueError(f"min_level must be one of {sorted(LEVELS)}")
    floor = LEVELS[min_level.upper()]
    groups: dict[str, dict] = {}
    for line in load_logs():
        if LEVELS.get(line.level, 0) < floor or (service and line.service != service):
            continue
        sig = f"[{line.service}] {error_signature(line.message)}"
        g = groups.setdefault(
            sig, {"signature": sig, "count": 0, "tenants": Counter(), "first_seen": line.ts, "last_seen": line.ts}
        )
        g["count"] += 1
        g["tenants"][line.tenant or "unknown"] += 1
        g["last_seen"] = line.ts
    ranked = sorted(groups.values(), key=lambda g: g["count"], reverse=True)[:top]
    for g in ranked:
        total = g["count"]
        tenant, n = g["tenants"].most_common(1)[0]
        g["tenants"] = dict(g["tenants"].most_common())
        g["concentration"] = {"top_tenant": tenant, "share": round(n / total, 2)}
        g["scope_hint"] = "single-tenant (likely config)" if n / total >= 0.7 else "multi-tenant (likely platform)"
    return {"groups": ranked, "distinct_signatures": len(groups)}


# --------------------------------------------------------------------------- JWT
def _b64url_json(segment: str) -> dict:
    padded = segment + "=" * (-len(segment) % 4)
    return json.loads(base64.urlsafe_b64decode(padded.encode()))


def decode_jwt(token: str, expected_audience: str | None = None, expected_issuer: str | None = None,
               now: datetime | None = None) -> dict:
    """Decode a JWT WITHOUT verifying the signature and flag common SSO problems.

    This is a diagnostic tool: never use the output to make an authorization decision.
    """
    parts = token.strip().split(".")
    if len(parts) != 3:
        raise ValueError("Not a JWT: expected three dot-separated segments")
    header, claims = _b64url_json(parts[0]), _b64url_json(parts[1])
    now = now or datetime.now(timezone.utc)
    findings: list[str] = []

    def ts(name: str) -> str | None:
        return datetime.fromtimestamp(claims[name], timezone.utc).isoformat() if name in claims else None

    if "exp" in claims and claims["exp"] < now.timestamp():
        findings.append(f"EXPIRED: exp {ts('exp')} is before now {now.isoformat()}")
    if "nbf" in claims and claims["nbf"] > now.timestamp() + 60:
        findings.append("NOT YET VALID: nbf is in the future (possible clock skew)")
    if "iat" in claims and claims["iat"] > now.timestamp() + 60:
        findings.append("CLOCK SKEW: iat is more than 60s in the future")
    aud = claims.get("aud")
    if expected_audience and expected_audience not in (aud if isinstance(aud, list) else [aud]):
        findings.append(f"AUDIENCE MISMATCH: expected {expected_audience!r}, token has {aud!r}")
    if expected_issuer and claims.get("iss") != expected_issuer:
        findings.append(f"ISSUER MISMATCH: expected {expected_issuer!r}, token has {claims.get('iss')!r}")
    if header.get("alg", "").lower() == "none":
        findings.append("INSECURE: alg=none")

    return {
        "header": header,
        "claims": claims,
        "times": {"iat": ts("iat"), "nbf": ts("nbf"), "exp": ts("exp")},
        "findings": findings or ["No obvious problems in claims (signature NOT verified)"],
        "signature_verified": False,
    }


# --------------------------------------------------------------------------- knowledge base
def _tokens(text: str) -> list[str]:
    return re.findall(r"[a-z0-9_]+", text.lower())


def load_kb() -> dict[str, dict]:
    docs = {}
    for path in sorted((DATA_DIR / "kb").glob("*.md")):
        text = path.read_text(encoding="utf-8")
        title = re.search(r"^title:\s*(.+)$", text, re.MULTILINE)
        docs[path.stem] = {"slug": path.stem, "title": title[1] if title else path.stem, "text": text}
    return docs


def search_kb(query: str, top: int = 3) -> list[dict]:
    """Tiny TF-IDF ranking. Swap for embeddings + a vector store as a stretch goal."""
    docs = load_kb()
    if not docs:
        return []
    q = set(_tokens(query))
    df = Counter(t for d in docs.values() for t in set(_tokens(d["text"])))
    n = len(docs)
    results = []
    for d in docs.values():
        tf = Counter(_tokens(d["text"]))
        score = sum((tf[t] / (1 + len(tf))) * math.log((n + 1) / (1 + df[t]) + 1) for t in q if t in tf)
        if score > 0:
            snippet = next((ln.strip() for ln in d["text"].splitlines() if ln.startswith("# ")), d["title"])
            results.append({"slug": d["slug"], "title": d["title"], "score": round(score, 4),
                            "snippet": snippet, "uri": f"runbook://{d['slug']}"})
    return sorted(results, key=lambda r: r["score"], reverse=True)[:top]


def get_runbook(slug: str) -> str:
    docs = load_kb()
    if slug not in docs:
        raise KeyError(f"Unknown runbook {slug!r}. Available: {', '.join(docs)}")
    return docs[slug]["text"]


# --------------------------------------------------------------------------- incidents
def load_incidents() -> list[dict]:
    return json.loads((DATA_DIR / "incidents.json").read_text(encoding="utf-8"))


def get_incident(incident_id: str) -> dict:
    for inc in load_incidents():
        if inc["id"].lower() == incident_id.lower():
            return inc
    raise KeyError(f"Incident {incident_id!r} not found")


def write_incident_report(incident_id: str, root_cause: str, evidence: list[str],
                          next_steps: list[str], customer_summary: str) -> dict:
    inc = get_incident(incident_id)
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    path = REPORTS_DIR / f"{inc['id']}.md"
    body = "\n".join([
        f"# {inc['id']}: {inc['title']}",
        "",
        f"**Severity:** {inc['severity']}  ",
        f"**Generated:** {datetime.now(timezone.utc).isoformat(timespec='seconds')}",
        "",
        "## Root cause",
        root_cause,
        "",
        "## Evidence",
        *[f"- {e}" for e in evidence],
        "",
        "## Next steps",
        *[f"- {s}" for s in next_steps],
        "",
        "## Customer-facing summary",
        customer_summary,
        "",
    ])
    path.write_text(body, encoding="utf-8")
    return {"path": str(path), "bytes": len(body.encode())}
