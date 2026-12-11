"""Benchmark the MCP server: can an AI answer all of AID's benchmark questions (105) using ONLY the MCP tools?

    python -m evals.run_mcp_evals                    # all questions; needs AID_API_KEY (and optionally AID_BACKUP_API_KEY)
    python -m evals.run_mcp_evals --only rice        # questions whose id contains "rice"
    python -m evals.run_mcp_evals --category refuse  # one category (refuse, ranking, multilingual...)
    python -m evals.run_mcp_evals --limit 20         # a quick run on the first 20

The AI gets nothing but what the MCP server offers: its instructions and its tools, called
over the real MCP protocol (in-memory transport). When done, it calls final_answer with its
answer and the SQL behind it. The server re-runs that SQL, and the result is scored with the
same rules as the main AID benchmark (evals/run_evals.py).
"""
from __future__ import annotations

import argparse
import json
import os
import time
from datetime import datetime

import anyio

from app.db import SafeDB
from evals.run_evals import HERE, load, score

FINAL = {"type": "function", "function": {
    "name": "final_answer",
    "description": "Give the final answer to the user. Call this exactly once, at the end.",
    "parameters": {"type": "object", "required": ["answer"], "properties": {
        "answer": {"type": "string", "description": "Short answer with units, period and source. If the data "
                                                    "cannot answer the question, say so plainly."},
        "sql": {"type": "string", "description": "The single SELECT whose result supports the answer ('' if none)."}}}}}
MAX_STEPS = 8


def openai_tools(mcp_tools) -> list[dict]:
    return [{"type": "function", "function": {"name": t.name, "description": t.description or "",
                                              "parameters": t.input_schema}} for t in mcp_tools] + [FINAL]


def result_text(r) -> str:
    if r.structured_content is not None:
        body = json.dumps(r.structured_content, ensure_ascii=False, default=str)
    else:
        body = "\n".join(getattr(c, "text", "") for c in r.content)
    return ("ERROR: " if r.is_error else "") + body[:6000]


async def ask(client, model, tools: list[dict], instructions: str, question: str,
              used: list[str] | None = None) -> tuple[dict | None, int]:
    """One question, answered only through MCP tool calls. Returns (final, number of tool calls).
    `used` collects the names of the tools called (for the report)."""
    messages = [{"role": "system", "content": instructions}, {"role": "user", "content": question}]
    calls = 0
    used = used if used is not None else []
    for _ in range(MAX_STEPS):
        reply = await anyio.to_thread.run_sync(model.chat, messages, tools)
        tcs = reply["tool_calls"]
        if not tcs:  # model answered in plain text
            return {"answer": reply.get("content") or "", "sql": ""}, calls
        messages.append({"role": "assistant", "content": reply.get("content"), "tool_calls": [
            {"id": c["id"], "type": "function", "function": {"name": c["name"], "arguments": c["arguments"] or "{}"},
             **({"extra_content": c["extra_content"]} if c.get("extra_content") else {})} for c in tcs]})
        for c in tcs:
            try:
                args = json.loads(c["arguments"] or "{}")
            except json.JSONDecodeError:
                args = {}
            if c["name"] == "final_answer":
                return {"answer": str(args.get("answer", "")), "sql": str(args.get("sql", "") or "")}, calls
            calls += 1
            used.append(c["name"])
            r = await client.call_tool(c["name"], args)
            messages.append({"role": "tool", "tool_call_id": c["id"], "content": result_text(r)})
    return None, calls


def to_final(db: SafeDB, out: dict | None) -> dict | None:
    """Re-run the model's SQL ourselves, exactly like AID does, so only real database values are scored."""
    if out is None:
        return None
    table = {"columns": [], "rows": []}
    if out["sql"].strip():
        try:
            res = db.query(out["sql"])
            table = {"columns": res.columns, "rows": res.rows}
        except Exception as e:  # noqa: BLE001 - a bad final query just scores as missing values
            table["error"] = str(e)[:200]
    return {"answer": out["answer"], "sql": out["sql"], "table": table}


async def run(items: list[dict], model_factory) -> list[dict]:
    from mcp import Client

    from mcp_server.server import INSTRUCTIONS, mcp
    db = SafeDB()
    results = []
    async with Client(mcp) as client:
        tools = openai_tools((await client.list_tools()).tools)
        for it in items:
            t0 = time.time()
            err = ""
            used: list[str] = []
            try:
                out, calls = await ask(client, model_factory(), tools, INSTRUCTIONS, it["q"], used)
            except Exception as e:  # noqa: BLE001 - recorded as a failure, the run continues
                out, calls, err = None, 0, str(e)[:200]
            ok, why = score(it, to_final(db, out), db)
            results.append({"id": it["id"], "category": it["category"], "pass": ok,
                            "why": why + (f"; {err}" if err else ""), "tool_calls": calls, "tools": used,
                            "seconds": round(time.time() - t0, 1), "answer": (out or {}).get("answer", "")})
            print(f"{'PASS' if ok else 'FAIL'}  {it['id']:32s} {results[-1]['why']}  ({calls} tool calls)")
            await anyio.sleep(float(os.environ.get("AID_EVAL_PAUSE", "8")))  # free tiers: a few calls per minute
    return results


def report(results: list[dict]) -> str:
    n, p = len(results), sum(r["pass"] for r in results)
    out = HERE / "results"
    out.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y-%m-%d_%H%M")
    head = f"**Score: {p}/{n} ({100 * p / max(n, 1):.0f}%)** using only the MCP server's tools."
    cats: dict[str, list[int]] = {}
    tool_use: dict[str, int] = {}
    for r in results:
        cats.setdefault(r["category"], [0, 0])
        cats[r["category"]][0] += r["pass"]
        cats[r["category"]][1] += 1
        for t in r.get("tools", []):
            tool_use[t] = tool_use.get(t, 0) + 1
    avg = sum(r["tool_calls"] for r in results) / max(n, 1)
    md = [f"# India Data MCP benchmark {stamp}", "", head, "",
          f"Average tool calls per question: {avg:.1f}", "", "## By category", "", "| Category | Score |", "|---|---|"]
    md += [f"| {c} | {p_}/{n_} ({100 * p_ / n_:.0f}%) |" for c, (p_, n_) in sorted(cats.items())]
    md += ["", "## Tools the AI chose", "", "| Tool | Calls |", "|---|---|"]
    md += [f"| {t} | {k} |" for t, k in sorted(tool_use.items(), key=lambda kv: -kv[1])]
    md += ["", "## Every question", "", "| Question | Result | Why | Tools | Time |", "|---|---|---|---|---|"]
    md += [f"| {r['id']} | {'✅' if r['pass'] else '❌'} | {r['why']} | {', '.join(r.get('tools', [])) or '-'} | "
           f"{r['seconds']}s |" for r in results]
    (out / f"mcp_{stamp}.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    (out / f"mcp_{stamp}.json").write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nScore: {p}/{n} = {100 * p / max(n, 1):.0f}%\nSaved evals/results/mcp_{stamp}.md")
    return f"{p}/{n}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="", help="only question ids containing this text")
    ap.add_argument("--category", default="", help="only this category (e.g. refuse, ranking, multilingual)")
    ap.add_argument("--limit", type=int, default=0, help="only the first N questions")
    args = ap.parse_args()
    if not os.environ.get("AID_API_KEY"):
        raise SystemExit("Set AID_API_KEY first (your free Gemini key), the same as for AID.")
    from app.agent import OpenAICompatible
    items = [i for i in load() if args.only in i["id"] and (not args.category or i["category"] == args.category)]
    if args.limit:
        items = items[: args.limit]
    print(f"{len(items)} questions, MCP tools only\n")
    report(anyio.run(run, items, OpenAICompatible))


if __name__ == "__main__":
    main()
