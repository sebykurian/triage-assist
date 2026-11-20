"""End-to-end evals: run the real agent (Claude + MCP server) on fixed cases and score the outcome.

Why this matters: unit tests prove the tools work; evals prove the *system* (model + tool design +
skill instructions) gets the right answer. Change a tool description or the skill, re-run, and compare.

    python evals/run_evals.py                          # all cases, base prompt
    python evals/run_evals.py --skill skills/incident-triage   # same cases with the skill loaded
    python evals/run_evals.py --offline                # harness smoke test without an API key

Scores per case (0/1 each): answer mentions an expected finding, scope is right (when specified),
all required tools were called, no tool errors. Results are written to evals/results/<timestamp>.json.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "host"))
sys.path.insert(0, str(ROOT / "src"))

from agent import DEFAULT_MODEL, ClaudeModel, ScriptedModel, run_agent, server_target  # noqa: E402


def score(case: dict, text: str, tool_calls: list[dict]) -> dict:
    low = text.lower()
    called = {c["name"] for c in tool_calls}
    scope = case.get("expect_scope", "")
    checks = {
        "finding": any(k.lower() in low for k in case["expect_any"]),
        "required_tools": set(case["required_tools"]) <= called,
        "no_tool_errors": not any(c["is_error"] for c in tool_calls) or case["id"].startswith("no-"),
    }
    if scope == "multi":
        checks["scope"] = any(w in low for w in ("multiple", "several", "all tenants", "multi-tenant", "platform"))
    elif scope:
        checks["scope"] = scope in low
    return {"checks": checks, "score": sum(checks.values()) / len(checks)}


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--skill", type=Path)
    ap.add_argument("--model", default=DEFAULT_MODEL)
    ap.add_argument("--offline", action="store_true")
    ap.add_argument("--only", help="run a single case id")
    args = ap.parse_args()

    cases = [json.loads(l) for l in (ROOT / "evals" / "cases.jsonl").read_text().splitlines() if l.strip()]
    if args.only:
        cases = [c for c in cases if c["id"] == args.only]

    rows = []
    for case in cases:
        model = ScriptedModel() if args.offline else ClaudeModel(args.model)
        t0 = time.time()
        res = await run_agent(case["task"], model=model, server=server_target(None, None), skill=args.skill,
                              auto_approve=True, verbose=False)
        s = score(case, res.final_text, res.tool_calls)
        rows.append({"id": case["id"], **s, "turns": res.turns, "tool_calls": [c["name"] for c in res.tool_calls],
                     "usage": res.usage, "seconds": round(time.time() - t0, 1), "answer": res.final_text})
        mark = "PASS" if s["score"] == 1 else "FAIL"
        print(f"{mark} {case['id']:<26} score={s['score']:.2f} turns={res.turns} {s['checks']}")

    avg = sum(r["score"] for r in rows) / max(len(rows), 1)
    out_dir = ROOT / "evals" / "results"
    out_dir.mkdir(exist_ok=True)
    out = out_dir / f"{time.strftime('%Y%m%d-%H%M%S')}{'-skill' if args.skill else ''}.json"
    out.write_text(json.dumps({"model": "offline" if args.offline else args.model, "skill": str(args.skill or ""),
                               "average": avg, "cases": rows}, indent=2))
    print(f"\naverage score {avg:.2f}  ->  {out.relative_to(ROOT)}")


if __name__ == "__main__":
    asyncio.run(main())
