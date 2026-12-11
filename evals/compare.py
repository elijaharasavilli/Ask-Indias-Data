"""Compare every saved eval run in one table (model, split, accuracy, speed).

    python -m evals.compare            # prints a Markdown table
    python -m evals.compare --save     # also writes evals/MODEL-COMPARISON.md (commit this file)
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent


def runs() -> list[dict]:
    out = []
    for f in sorted((HERE / "results").glob("*.json")):
        data = json.loads(f.read_text(encoding="utf-8"))
        if isinstance(data, list):  # runs saved before model names were recorded
            data = {"model": "unknown (older run)", "split": "all", "date": f.stem, "results": data}
        res = data["results"]
        if not res:
            continue
        secs = sorted(r["seconds"] for r in res)
        out.append({
            "date": data["date"], "model": data["model"], "split": data["split"],
            "passed": sum(r["pass"] for r in res), "total": len(res),
            "median_s": secs[len(secs) // 2], "p95_s": secs[min(len(secs) - 1, int(len(secs) * 0.95))],
            "sql_calls": round(sum(r["sql_calls"] for r in res) / len(res), 1),
        })
    return out


def table(rows: list[dict]) -> str:
    lines = ["| Date | Model | Split | Accuracy | Median time | p95 time | SQL calls per question |",
             "|---|---|---|---|---|---|---|"]
    for r in rows:
        pct = 100 * r["passed"] / r["total"]
        lines.append(f"| {r['date']} | {r['model']} | {r['split']} | {r['passed']}/{r['total']} ({pct:.0f}%) "
                     f"| {r['median_s']}s | {r['p95_s']}s | {r['sql_calls']} |")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--save", action="store_true")
    args = ap.parse_args()
    rows = runs()
    if not rows:
        raise SystemExit("No runs yet. Run: python -m evals.run_evals --model <name>")
    md = table(rows)
    print(md)
    if args.save:
        (HERE / "MODEL-COMPARISON.md").write_text("# AID model comparison\n\n" + md + "\n", encoding="utf-8")
        print("Saved evals/MODEL-COMPARISON.md")


if __name__ == "__main__":
    main()
