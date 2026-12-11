"""Show what the agent actually said for every failed question in the latest run.

    python -m evals.show_fails              # latest run
    python -m evals.show_fails 2026-12-11_1230
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

RESULTS = Path(__file__).resolve().parent / "results"


def main():
    files = sorted(RESULTS.glob("*.json"))
    if len(sys.argv) > 1:
        files = [RESULTS / f"{sys.argv[1]}.json"]
    if not files or not files[-1].exists():
        raise SystemExit("No saved runs found in evals/results.")
    data = json.loads(files[-1].read_text(encoding="utf-8"))
    results = data["results"] if isinstance(data, dict) else data
    fails = [r for r in results if not r["pass"]]
    print(f"{files[-1].name}: {len(fails)} failed\n")
    for r in fails:
        print("=" * 70)
        print(f"{r['id']}   ({r['why']})")
        print(f"ANSWER: {r.get('answer', '').strip()[:600]}")
        print(f"SQL:    {r.get('sql', '').strip()[:400]}\n")


if __name__ == "__main__":
    main()
