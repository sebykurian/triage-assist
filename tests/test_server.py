"""Protocol-level tests: talk to the server exactly like a host would, but in-process (fast, no subprocess)."""

import base64
import json
import time

import pytest
from mcp import Client

from triage_mcp import core
from triage_mcp.server import mcp

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


def _jwt(claims: dict) -> str:
    enc = lambda d: base64.urlsafe_b64encode(json.dumps(d).encode()).rstrip(b"=").decode()  # noqa: E731
    return f"{enc({'alg': 'RS256', 'typ': 'JWT'})}.{enc(claims)}.sig"


async def test_lists_expected_tools():
    async with Client(mcp) as c:
        names = {t.name for t in (await c.list_tools()).tools}
    assert {"get_incident", "search_logs", "summarize_errors", "decode_jwt", "search_kb",
            "get_runbook", "write_incident_report", "list_open_incidents"} <= names


async def test_read_only_annotations():
    async with Client(mcp) as c:
        tools = {t.name: t for t in (await c.list_tools()).tools}
    assert tools["search_logs"].annotations.read_only_hint is True
    assert tools["write_incident_report"].annotations.read_only_hint is False


async def test_summarize_errors_finds_sso_cluster():
    async with Client(mcp) as c:
        r = await c.call_tool("summarize_errors", {"service": "auth-svc"})
    data = json.loads(r.content[0].text)
    top = data["groups"][0]
    assert "invalid_grant" in top["signature"]
    assert top["concentration"]["top_tenant"] == "contoso-bank"
    assert top["scope_hint"].startswith("single-tenant")


async def test_search_logs_filters_and_truncates():
    async with Client(mcp) as c:
        r = await c.call_tool("search_logs", {"query": "UNAVAILABLE", "min_level": "ERROR", "limit": 2})
    data = json.loads(r.content[0].text)
    assert data["returned"] == 2 and data["truncated"] is True
    assert all("UNAVAILABLE" in ln["message"] for ln in data["lines"])


async def test_unknown_incident_returns_helpful_error():
    async with Client(mcp) as c:
        r = await c.call_tool("get_incident", {"incident_id": "INC-0000"})
    assert r.is_error
    assert "not found" in r.content[0].text  # the model needs the reason, not a generic failure


async def test_bad_level_is_reported():
    async with Client(mcp) as c:
        r = await c.call_tool("search_logs", {"min_level": "LOUD"})
    assert r.is_error and "min_level" in r.content[0].text


async def test_kb_search_ranks_right_runbook():
    async with Client(mcp) as c:
        r = await c.call_tool("search_kb", {"query": "SAML AudienceRestriction entity id"})
    assert json.loads(r.content[0].text)["slug"] == "saml-audience-restriction"


async def test_runbook_resource_and_prompt():
    async with Client(mcp) as c:
        res = await c.read_resource("runbook://db-pool-exhausted")
        prompt = await c.get_prompt("triage_incident", {"incident_id": "INC-1003"})
    assert "HikariCP" in res.contents[0].text
    assert "INC-1003" in prompt.messages[0].content.text


async def test_decode_jwt_flags_expired_and_audience():
    token = _jwt({"iss": "https://idp.example.com", "aud": "client-a", "exp": int(time.time()) - 3600,
                  "iat": int(time.time()) - 7200})
    async with Client(mcp) as c:
        r = await c.call_tool("decode_jwt", {"token": token, "expected_audience": "client-b"})
    findings = " ".join(json.loads(r.content[0].text)["findings"])
    assert "EXPIRED" in findings and "AUDIENCE MISMATCH" in findings


async def test_write_report(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "REPORTS_DIR", tmp_path)
    async with Client(mcp) as c:
        r = await c.call_tool("write_incident_report", {
            "incident_id": "INC-1001", "root_cause": "IdP code reuse", "evidence": ["42 invalid_grant"],
            "next_steps": ["enable sticky sessions"], "customer_summary": "Logins failed; fixed."})
    assert not r.is_error
    assert (tmp_path / "INC-1001.md").read_text().startswith("# INC-1001")


def test_error_signature_normalizes_ids():
    a = core.error_signature("failed user=123 tenant=x deadline=50ms")
    b = core.error_signature("failed user=999 tenant=y deadline=75ms")
    assert a == b
