"""MCP server: exposes triage tools, runbook resources and prompts.

Run it:
    python -m triage_mcp.server                      # stdio (Claude Desktop / Claude Code / host/agent.py)
    python -m triage_mcp.server --http --port 8000   # Streamable HTTP at http://127.0.0.1:8000/mcp
    MCP_AUTH_TOKEN=secret python -m triage_mcp.server --http   # require "Authorization: Bearer secret"

Built on the official MCP Python SDK v2 (`MCPServer`, formerly `FastMCP` in v1).
"""

from __future__ import annotations

import argparse
import hmac
import json
import logging
import os
import sys
from collections.abc import Callable
from functools import wraps
from typing import Any

from mcp.server.mcpserver import Context, MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from . import core

# stdio servers must never print to stdout (it carries the JSON-RPC stream). Log to stderr.
logging.basicConfig(stream=sys.stderr, level=os.environ.get("LOG_LEVEL", "INFO"))
log = logging.getLogger("triage_mcp")

READ_ONLY = ToolAnnotations(readOnlyHint=True, idempotentHint=True, openWorldHint=False)

mcp = MCPServer(
    name="triage-assist",
    version="0.1.0",
    instructions=(
        "Tools for triaging production incidents on a contact-center platform. "
        "Typical flow: get_incident -> summarize_errors -> search_logs to confirm -> "
        "search_kb for a runbook -> write_incident_report. Cite log lines as evidence. "
        "decode_jwt does not verify signatures; use it only for diagnosis."
    ),
)




def expected_errors(fn: Callable[..., Any]) -> Callable[..., Any]:
    """Turn known, user-fixable failures into ToolError so the model sees the message.

    The SDK hides the text of unexpected exceptions from the client (it could leak internals),
    so a bare KeyError would reach the model as just "Error executing tool X". Raising ToolError
    is the explicit "this message is safe and useful to show" signal, letting the model self-correct.
    """

    @wraps(fn)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        try:
            return fn(*args, **kwargs)
        except (KeyError, ValueError) as exc:
            raise ToolError(str(exc).strip("'\"")) from exc

    return wrapper


# ============================================================================ tools
@mcp.tool(annotations=READ_ONLY)
@expected_errors
def get_incident(incident_id: str) -> dict:
    """Fetch an incident ticket (title, severity, tenant, description) by ID, e.g. INC-1001."""
    return core.get_incident(incident_id)


@mcp.tool(annotations=READ_ONLY)
@expected_errors
def list_open_incidents() -> list[dict]:
    """List open incidents with ID, title and severity."""
    return [{k: i[k] for k in ("id", "title", "severity", "tenant")} for i in core.load_incidents()
            if i["status"] == "open"]


@mcp.tool(annotations=READ_ONLY)
@expected_errors
def search_logs(
    query: str = "",
    service: str | None = None,
    tenant: str | None = None,
    min_level: str = "INFO",
    since: str | None = None,
    until: str | None = None,
    limit: int = 50,
) -> dict:
    """Search platform logs.

    Args:
        query: case-insensitive regex matched against the message, e.g. "invalid_grant|SAML".
        service: exact service name: auth-svc, dialer-svc, agent-ws, report-svc, script-engine.
        tenant: exact tenant id, e.g. contoso-bank.
        min_level: INFO, WARN or ERROR.
        since / until: ISO-8601 timestamps, e.g. 2026-11-18T09:00:00Z.
        limit: max lines returned (1-500). Check `truncated` and narrow the search if true.
    """
    return core.search_logs(query, service, tenant, min_level, since, until, limit)


@mcp.tool(annotations=READ_ONLY)
async def summarize_errors(ctx: Context, service: str | None = None, min_level: str = "ERROR",
                           top: int = 10) -> dict:
    """Group errors by normalized signature with counts, per-tenant breakdown, first/last seen
    and a scope hint (single-tenant => likely customer config, multi-tenant => likely platform).
    Start triage here before reading individual log lines."""
    # Progress notifications let hosts show a spinner/progress bar on long-running tools.
    # (Server->client logging via ctx.info() is deprecated in the 2026-07-28 spec; log to stderr.)
    log.info("summarize_errors service=%s min_level=%s", service, min_level)
    await ctx.report_progress(0, 1, "scanning logs")
    try:
        result = core.summarize_errors(service, min_level, top)
    except (KeyError, ValueError) as exc:
        raise ToolError(f"invalid argument: {exc}") from exc
    await ctx.report_progress(1, 1, "done")
    return result


@mcp.tool(annotations=READ_ONLY)
@expected_errors
def decode_jwt(token: str, expected_audience: str | None = None, expected_issuer: str | None = None) -> dict:
    """Decode an OIDC/JWT token (signature NOT verified) and flag expiry, clock skew,
    audience and issuer mismatches. For SSO troubleshooting only."""
    return core.decode_jwt(token, expected_audience, expected_issuer)


@mcp.tool(annotations=READ_ONLY)
@expected_errors
def search_kb(query: str, top: int = 3) -> list[dict]:
    """Search the runbook knowledge base. Returns slugs; read the full runbook via the
    runbook://{slug} resource or the get_runbook tool."""
    return core.search_kb(query, top)


@mcp.tool(annotations=READ_ONLY)
@expected_errors
def get_runbook(slug: str) -> str:
    """Return the full markdown text of a runbook by slug (from search_kb results)."""
    return core.get_runbook(slug)


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=True))
@expected_errors
def write_incident_report(incident_id: str, root_cause: str, evidence: list[str],
                          next_steps: list[str], customer_summary: str) -> dict:
    """Write an RCA report for an incident to the reports folder (overwrites the previous one).

    Args:
        evidence: concrete facts, each citing a log line, count or runbook.
        customer_summary: 2-4 plain-language sentences with no internal jargon.
    """
    log.info("writing report for %s", incident_id)
    return core.write_incident_report(incident_id, root_cause, evidence, next_steps, customer_summary)


# ============================================================================ resources
@mcp.resource("runbook://{slug}", mime_type="text/markdown")
def runbook_resource(slug: str) -> str:
    """A runbook from the knowledge base."""
    return core.get_runbook(slug)


@mcp.resource("incidents://open", mime_type="application/json")
def open_incidents_resource() -> str:
    """All open incidents as JSON."""
    return json.dumps([i for i in core.load_incidents() if i["status"] == "open"], indent=2)


# ============================================================================ prompts
@mcp.prompt()
def triage_incident(incident_id: str) -> str:
    """Step-by-step triage of an incident using this server's tools."""
    return (
        f"Triage incident {incident_id}.\n"
        "1. get_incident to read the ticket.\n"
        "2. summarize_errors (filter by the likely service) and decide single-tenant vs platform-wide.\n"
        "3. search_logs to pull 3-5 representative lines and the first occurrence.\n"
        "4. search_kb + get_runbook for the matching runbook.\n"
        "5. State the root cause with confidence (high/medium/low) and the evidence.\n"
        "6. Ask before calling write_incident_report."
    )


@mcp.prompt()
def customer_update(incident_id: str, audience: str = "customer admin") -> str:
    """Draft a status update for a customer about an incident."""
    return (
        f"Using get_incident({incident_id!r}) and what you found, write a short status update for a "
        f"{audience}: what happened, impact, what we're doing, what we need from them, next update time. "
        "No internal hostnames, trace IDs or blame."
    )


# ============================================================================ HTTP + auth
def build_http_app(host: str = "127.0.0.1"):
    """Streamable HTTP app, optionally protected by a static bearer token.

    A static token is fine for a demo. In production use the SDK's OAuth support
    (MCPServer(auth=..., token_verifier=...)) so the server acts as an OAuth resource server.
    """
    # `host` drives the SDK's DNS-rebinding protection (allowed Host headers).
    app = mcp.streamable_http_app(host=host)
    token = os.environ.get("MCP_AUTH_TOKEN")
    if not token:
        log.warning("MCP_AUTH_TOKEN not set: HTTP endpoint is UNAUTHENTICATED (local dev only)")
        return app

    from starlette.middleware.base import BaseHTTPMiddleware
    from starlette.responses import JSONResponse

    class BearerAuth(BaseHTTPMiddleware):
        async def dispatch(self, request, call_next):
            supplied = request.headers.get("authorization", "").removeprefix("Bearer ").strip()
            if not hmac.compare_digest(supplied, token):
                return JSONResponse({"error": "unauthorized"}, status_code=401,
                                    headers={"WWW-Authenticate": "Bearer"})
            return await call_next(request)

    app.add_middleware(BearerAuth)
    return app


def main() -> None:
    parser = argparse.ArgumentParser(description="Triage Assist MCP server")
    parser.add_argument("--http", action="store_true", help="serve Streamable HTTP instead of stdio")
    parser.add_argument("--host", default=os.environ.get("HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8000")))
    args = parser.parse_args()
    if args.http:
        import uvicorn

        uvicorn.run(build_http_app(args.host), host=args.host, port=args.port, log_level="info")
    else:
        mcp.run("stdio")


if __name__ == "__main__":
    main()
