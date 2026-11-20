"""A minimal MCP *host*: connects an LLM (Claude) to an MCP server and runs the agent loop.

This is the part most tutorials skip, and the part forward-deployed / AI engineers build for
customers. It shows the whole contract:

    1. Connect to the server (stdio subprocess or Streamable HTTP URL) and handshake.
    2. Discover tools, convert MCP tool schemas -> Anthropic tool definitions.
    3. Loop: model proposes tool calls -> host executes them via MCP -> results go back to the model.
    4. Guardrails: max turns, human approval for non-read-only tools, error results the model can
       recover from, and a transcript you can feed into evals.

Usage:
    export ANTHROPIC_API_KEY=...
    python host/agent.py "Triage INC-1001"
    python host/agent.py --skill skills/incident-triage "Triage INC-1002 and write the report"
    python host/agent.py --server http://127.0.0.1:8000/mcp --token secret "List open incidents"
    python host/agent.py --offline "Triage INC-1001"   # no API key: scripted model, tests the plumbing
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from mcp import Client, StdioServerParameters

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MODEL = os.environ.get("ANTHROPIC_MODEL", "claude-sonnet-5-5")

BASE_SYSTEM = (
    "You are a senior support engineer triaging production incidents on a contact-center platform. "
    "Use the tools to gather evidence before concluding. Prefer summarize_errors before raw log "
    "searches. Quote concrete evidence (counts, tenants, timestamps, log lines). If evidence is weak, "
    "say so and give your confidence. Be concise."
)


# --------------------------------------------------------------------------- connection
def server_target(spec: str | None, token: str | None) -> Any:
    """Return what mcp.Client accepts: a URL (HTTP) or StdioServerParameters (subprocess)."""
    if spec and spec.startswith(("http://", "https://")):
        if token:
            # Custom headers need an explicit transport; see mcp.client.streamable_http.
            import httpx2  # the HTTP client the MCP SDK v2 is built on
            from mcp.client.streamable_http import streamable_http_client

            return streamable_http_client(spec, http_client=httpx2.AsyncClient(
                headers={"Authorization": f"Bearer {token}"}, timeout=30))
        return spec
    env = {**os.environ, "PYTHONPATH": str(ROOT / "src")}
    return StdioServerParameters(command=sys.executable, args=["-m", "triage_mcp.server"], env=env, cwd=str(ROOT))


def to_anthropic_tools(mcp_tools: list[Any]) -> list[dict]:
    return [
        {"name": t.name, "description": t.description or "", "input_schema": t.input_schema}
        for t in mcp_tools
    ]


def result_text(result: Any) -> str:
    """Flatten an MCP CallToolResult into text for the model."""
    parts = [c.text for c in result.content if getattr(c, "type", "") == "text"]
    if not parts and result.structured_content is not None:
        parts = [json.dumps(result.structured_content)]
    return "\n".join(parts) or "(no content)"


# --------------------------------------------------------------------------- skills
def load_skill(path: Path) -> str:
    """Load a Claude Skill folder into the system prompt.

    Claude apps load skills with *progressive disclosure*: only name+description sit in context
    until the skill is relevant, then SKILL.md is read, then reference files on demand.
    This host does the simple version: SKILL.md body + a list of reference files the model
    can ask for through the get_runbook-style pattern if you extend it.
    """
    skill_md = (path / "SKILL.md").read_text(encoding="utf-8")
    refs = sorted(p.relative_to(path).as_posix() for p in path.rglob("*") if p.is_file() and p.name != "SKILL.md")
    ref_text = ""
    for rel in refs:
        ref_text += f"\n\n<reference path='{rel}'>\n{(path / rel).read_text(encoding='utf-8')}\n</reference>"
    return f"<skill>\n{skill_md}\n{ref_text}\n</skill>"


# --------------------------------------------------------------------------- models
class ClaudeModel:
    def __init__(self, model: str):
        import anthropic

        self.client = anthropic.Anthropic()
        self.model = model

    def step(self, system: str, messages: list[dict], tools: list[dict]) -> dict:
        resp = self.client.messages.create(
            model=self.model, max_tokens=4096, system=system, messages=messages, tools=tools,
        )
        return {"stop_reason": resp.stop_reason, "content": [b.model_dump(exclude_none=True) for b in resp.content],
                "usage": resp.usage.model_dump() if resp.usage else {}}


class ScriptedModel:
    """Offline stand-in for Claude so you can test the host<->server plumbing with no API key.
    It always runs the same INC-1001 triage plan."""

    PLAN = [
        ("get_incident", {"incident_id": "INC-1001"}),
        ("summarize_errors", {"service": "auth-svc"}),
        ("search_logs", {"query": "invalid_grant", "tenant": "contoso-bank", "min_level": "ERROR", "limit": 3}),
        ("search_kb", {"query": "oidc invalid_grant login redirect"}),
    ]

    def __init__(self) -> None:
        self.i = 0

    def step(self, system: str, messages: list[dict], tools: list[dict]) -> dict:
        if self.i < len(self.PLAN):
            name, args = self.PLAN[self.i]
            self.i += 1
            return {"stop_reason": "tool_use", "usage": {},
                    "content": [{"type": "tool_use", "id": f"toolu_{self.i}", "name": name, "input": args}]}
        return {"stop_reason": "end_turn", "usage": {}, "content": [{"type": "text", "text": (
            "[offline] Plumbing works: 4 tool calls round-tripped through MCP. "
            "Set ANTHROPIC_API_KEY and drop --offline for real reasoning.")}]}


# --------------------------------------------------------------------------- agent loop
@dataclass
class RunResult:
    final_text: str
    tool_calls: list[dict] = field(default_factory=list)
    turns: int = 0
    usage: dict = field(default_factory=lambda: {"input_tokens": 0, "output_tokens": 0})


async def run_agent(task: str, *, model: Any, server: Any, skill: Path | None = None, max_turns: int = 12,
                    auto_approve: bool = False, verbose: bool = True) -> RunResult:
    system = BASE_SYSTEM + ("\n\n" + load_skill(skill) if skill else "")
    out = RunResult(final_text="")

    async with Client(server) as client:
        tools_list = (await client.list_tools()).tools
        tools = to_anthropic_tools(tools_list)
        side_effecting = {t.name for t in tools_list if not (t.annotations and t.annotations.read_only_hint)}
        if verbose:
            print(f"connected to {client.server_info.name} ({len(tools)} tools)", file=sys.stderr)

        messages: list[dict] = [{"role": "user", "content": task}]
        for turn in range(1, max_turns + 1):
            out.turns = turn
            resp = await asyncio.to_thread(model.step, system, messages, tools)
            for k in ("input_tokens", "output_tokens"):
                out.usage[k] += resp["usage"].get(k, 0) or 0
            messages.append({"role": "assistant", "content": resp["content"]})

            calls = [b for b in resp["content"] if b["type"] == "tool_use"]
            if not calls:
                out.final_text = "\n".join(b["text"] for b in resp["content"] if b["type"] == "text")
                return out

            results = []
            for call in calls:
                if verbose:
                    print(f"  -> {call['name']}({json.dumps(call['input'])[:120]})", file=sys.stderr)
                if call["name"] in side_effecting and not auto_approve:
                    answer = input(f"Allow {call['name']} (writes data)? [y/N] ").strip().lower()
                    if answer != "y":
                        results.append({"type": "tool_result", "tool_use_id": call["id"], "is_error": True,
                                        "content": "User declined this action. Ask what they want instead."})
                        continue
                result = await client.call_tool(call["name"], call["input"])
                text = result_text(result)
                out.tool_calls.append({"name": call["name"], "input": call["input"], "is_error": result.is_error})
                results.append({"type": "tool_result", "tool_use_id": call["id"],
                                "content": text[:20_000], "is_error": bool(result.is_error)})
            messages.append({"role": "user", "content": results})

    out.final_text = "Stopped: reached max turns without a final answer."
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description="Triage Assist agent host")
    ap.add_argument("task", help='e.g. "Triage INC-1001"')
    ap.add_argument("--server", help="MCP server URL (default: launch local server over stdio)")
    ap.add_argument("--token", default=os.environ.get("MCP_AUTH_TOKEN"), help="bearer token for HTTP server")
    ap.add_argument("--skill", type=Path, help="path to a skill folder, e.g. skills/incident-triage")
    ap.add_argument("--model", default=DEFAULT_MODEL)
    ap.add_argument("--max-turns", type=int, default=12)
    ap.add_argument("--yes", action="store_true", help="auto-approve side-effecting tools")
    ap.add_argument("--offline", action="store_true", help="scripted model, no API key needed")
    args = ap.parse_args()

    model = ScriptedModel() if args.offline else ClaudeModel(args.model)
    result = asyncio.run(run_agent(args.task, model=model, server=server_target(args.server, args.token),
                                   skill=args.skill, max_turns=args.max_turns, auto_approve=args.yes))
    print(result.final_text)
    print(f"\n[{result.turns} turns, {len(result.tool_calls)} tool calls, "
          f"{result.usage['input_tokens']} in / {result.usage['output_tokens']} out tokens]", file=sys.stderr)


if __name__ == "__main__":
    main()
