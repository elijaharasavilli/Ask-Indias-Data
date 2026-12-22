"""Measure how often the agent gets the right answer.

    python -m evals.run_evals              # run the agent on every question (needs AID_API_KEY)
    python -m evals.run_evals --only rice  # only questions whose id contains "rice"
    python -m evals.run_evals --check      # just check every golden query runs (no key needed)
    python -m evals.run_evals --split holdout            # only the held-out questions (never tuned on)
    python -m evals.run_evals --model gemini-3.6-flash   # one model only, no fallbacks (for a fair comparison)
    python -m evals.compare                # table of every saved run: model, split, accuracy, speed

Scoring ("execution accuracy"): run the golden SQL, take its result as the truth,
and check that the agent's final table contains the same values:
  - every golden number appears in the agent's table (within 1%),
  - every golden text value (e.g. a state name) appears, in the same order for rankings
    (questions marked ordered: false, like "compare A and B", accept any order).
Refuse questions pass when the agent says the data can't answer instead of giving a number.
Results are printed and saved to evals/results/ as Markdown and JSON.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import time
from datetime import datetime
from pathlib import Path

import yaml

from app.db import SafeDB

HERE = Path(__file__).resolve().parent
REFUSAL = re.compile(r"\b(not (available|included|in the data|have|cover)|no data|cannot|can't|does not (include|contain|have)|"
                     r"isn't|is not (available|included|possible)|only (rice|government|contains?|has|have|includes?|covers?|gives?)|"
                     r"no breakdown|not (a )?breakdown|not broken down|not split|unable|not possible|doesn't)\b", re.I)


def load() -> list[dict]:
    return yaml.safe_load((HERE / "questions.yaml").read_text(encoding="utf-8"))


def _norm_text(v) -> str:
    return re.sub(r"[^a-z]", "", str(v).lower().replace("&", "and"))


def _numbers(rows) -> list[float]:
    return [float(v) for r in rows for v in r if isinstance(v, (int, float)) and not isinstance(v, bool)]


def _texts(rows) -> list[str]:
    return [_norm_text(v) for r in rows for v in r if isinstance(v, str)]


def close(gold: float, got: float) -> bool:
    """Same value within 1% (or rounding), also when shown in a unit 1000x bigger or smaller:
    20758.7 thousand tonnes == 20.76 million tonnes. Rounding to the shown digits is allowed."""
    for factor in (1, 1000, 0.001):
        g = gold / factor
        if abs(g - got) <= max(0.01 * abs(g), 0.051 if factor == 1 else 0.0051 * max(1, abs(g))):
            return True
    return False


def _score_text(item: dict, final: dict | None) -> tuple[bool, str]:
    """Knowledge questions: the answer must mention the key facts."""
    text = re.sub(r"(?<=\d),(?=\d)", "", (final or {}).get("answer", "")).lower()  # "1,000" counts as "1000"
    missing = [w for w in item["expect_text"] if w.lower() not in text]
    return (not missing, "mentions key facts" if not missing else f"answer lacks: {', '.join(missing)}")


def _score_refusal(final: dict | None) -> tuple[bool, str]:
    if final is None:
        return True, "no answer given"
    if REFUSAL.search(final.get("answer", "")):
        return True, "said the data can't answer"
    return False, "gave an answer instead of refusing"


def _texts_in_order(want: list[str], got_txt: list[str], ordered: bool) -> tuple[bool, str]:
    if not ordered:  # "compare A and B": both must be there, in any order
        missing = [w for w in want if w not in got_txt]
        return (not missing, "match" if not missing else f"missing: {', '.join(missing)}")
    pos = -1
    for w in want:
        nxt = next((i for i in range(pos + 1, len(got_txt)) if got_txt[i] == w), None)
        if nxt is None:
            return False, f"missing or out of order: {w}"
        pos = nxt
    return True, "match"


def _score_table(item: dict, final: dict, db: SafeDB) -> tuple[bool, str]:
    """Data questions: every golden value must appear, and the names in the golden order."""
    gold = db.query(item["golden"]).rows
    got = (final.get("table") or {}).get("rows") or []
    got_nums, got_txt = _numbers(got), _texts(got)
    # state ids (e.g. 'UP') are accepted for state names
    ids = {_norm_text(r[0]): _norm_text(r[1]) for r in db.query("SELECT state_id, state_name FROM states").rows}
    got_txt = [ids.get(t, t) for t in got_txt]
    # numbers the user reads in the answer text also count ("20.76 million tonnes")
    text = re.sub(r"(?<=\d),(?=\d)", "", final.get("answer", ""))
    got_nums += [float(n) for n in re.findall(r"-?\d+(?:\.\d+)?", text)]
    for g in _numbers(gold):
        if not any(close(g, x) for x in got_nums):
            return False, f"missing value {g:g}"
    return _texts_in_order(_texts(gold), got_txt, item.get("ordered") is not False)


def score(item: dict, final: dict | None, db: SafeDB) -> tuple[bool, str]:
    if "expect_text" in item:
        return _score_text(item, final)
    if item.get("expect") == "refuse":
        return _score_refusal(final)
    if final is None:
        return False, "no final answer"
    return _score_table(item, final, db)


def check_golden(db: SafeDB, items: list[dict]) -> list[str]:
    problems = []
    for it in items:
        if it.get("expect") == "refuse" or "expect_text" in it:
            continue
        try:
            if not db.query(it["golden"]).rows:
                problems.append(f"{it['id']}: golden query returned no rows")
        except Exception as e:  # noqa: BLE001
            problems.append(f"{it['id']}: {e}")
    return problems


def _args() -> argparse.Namespace:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--split", choices=["all", "dev", "holdout"], default="all")
    ap.add_argument("--model", default="", help="test this one model with no fallback or backup models")
    ap.add_argument("--start-from", default="", help="skip questions before this id (to resume a stopped run)")
    return ap.parse_args()


def _pick(args: argparse.Namespace) -> list[dict]:
    items = [i for i in load() if args.only in i["id"] and args.split in ("all", i.get("split", "dev"))]
    if args.start_from:
        ids = [i["id"] for i in items]
        if args.start_from not in ids:
            raise SystemExit(f"No question with id {args.start_from}")
        items = items[ids.index(args.start_from):]
    return items


def _ask(it: dict, db: SafeDB, model) -> dict:
    """Run the agent on one question and score it. api_error = the AI never answered (not a real result)."""
    from app.agent import run_agent
    t0 = time.time()
    final, sql_calls, err = None, 0, ""
    for ev in run_agent(it["q"], db, model):
        if ev["type"] == "sql":
            sql_calls += 1
        elif ev["type"] == "answer":
            final = ev
        elif ev["type"] == "error":
            err = ev["message"]
    api_error = bool(err and final is None)
    ok, why = (False, f"API ERROR: {err[:120]}") if api_error else score(it, final, db)
    return {"id": it["id"], "split": it.get("split", "dev"), "category": it["category"], "pass": ok,
            "api_error": api_error, "why": why if not err else f"{why}; {err}",
            "seconds": round(time.time() - t0, 1), "sql_calls": sql_calls,
            "answer": (final or {}).get("answer", ""), "sql": (final or {}).get("sql", "")}


def _run_all(items: list[dict], db: SafeDB, model, split: str) -> tuple[list[dict], str | None]:
    """Ask every question. Stops after 3 API errors in a row (usually the free daily limit)."""
    results, errors_in_row = [], 0
    for it in items:
        r = _ask(it, db, model)
        results.append(r)
        errors_in_row = errors_in_row + 1 if r["api_error"] else 0
        print(f"{'PASS' if r['pass'] else 'ERROR' if r['api_error'] else 'FAIL'}  {it['id']:32s} {r['why']}")
        if errors_in_row >= 3:
            del results[-3:]  # those 3 never got an answer: leave them out so the score stays honest
            first = items[items.index(it) - 2]["id"]
            print("\nSTOPPED: the AI failed 3 times in a row (most likely the free daily limit).")
            print(f"Resume later with:  python -m evals.run_evals --split {split} --start-from {first}")
            return results, it["id"]
        time.sleep(float(os.environ.get("AID_EVAL_PAUSE", "8")))  # free tiers allow only a few calls per minute
    return results, None


def _tally(results: list[dict], field: str) -> dict[str, list[int]]:
    table: dict[str, list[int]] = {}
    for r in results:
        c = table.setdefault(r[field], [0, 0])
        c[0] += r["pass"]
        c[1] += 1
    return table


def _print_summary(results: list[dict], model_name: str, stopped_at: str | None) -> None:
    n, p = len(results), sum(r["pass"] for r in results)
    api_errors = sum(r["api_error"] for r in results)
    print(f"\nModel: {model_name}")
    print(f"Score: {p}/{n} = {100 * p / n:.0f}%" + (f"   (stopped early at {stopped_at})" if stopped_at else ""))
    if api_errors:
        print(f"  {api_errors} of these got no reply from the AI (API errors), so they count as fails.")
    for s, (a, b) in sorted(_tally(results, "split").items()):
        print(f"  split {s:12s} {a}/{b}")
    for c, (a, b) in sorted(_tally(results, "category").items()):
        print(f"  {c:18s} {a}/{b}")


def _save(results: list[dict], model_name: str, split: str, stopped_at: str | None) -> None:
    n, p = len(results), sum(r["pass"] for r in results)
    out = HERE / "results"
    out.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y-%m-%d_%H%M")
    meta = {"model": model_name, "split": split, "date": stamp, "score": p, "total": n,
            "api_errors": sum(r["api_error"] for r in results), "stopped_at": stopped_at}
    (out / f"{stamp}.json").write_text(json.dumps({**meta, "results": results}, indent=2, ensure_ascii=False), encoding="utf-8")
    md = [f"# AID eval {stamp}", "", f"Model: {model_name}", "", f"**Score: {p}/{n} ({100 * p / n:.0f}%)**", "",
          "| Split | Passed |", "|---|---|"]
    md += [f"| {s} | {a}/{b} |" for s, (a, b) in sorted(_tally(results, "split").items())]
    md += ["", "| Category | Passed |", "|---|---|"]
    md += [f"| {c} | {a}/{b} |" for c, (a, b) in sorted(_tally(results, "category").items())]
    md += ["", "| Question | Result | Why | Time | SQL calls |", "|---|---|---|---|---|"]
    md += [f"| {r['id']} | {'✅' if r['pass'] else '❌'} | {r['why']} | {r['seconds']}s | {r['sql_calls']} |" for r in results]
    (out / f"{stamp}.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"Saved evals/results/{stamp}.md")


def main():
    args = _args()
    db = SafeDB()
    items = _pick(args)
    if args.check:
        probs = check_golden(db, items)
        print("\n".join(probs) or f"All {len(items)} golden queries OK.")
        raise SystemExit(1 if probs else 0)
    if args.model:  # a fair comparison: every answer must come from this one model
        os.environ["AID_MODEL"] = args.model
        os.environ["AID_FALLBACK_MODELS"] = ""
        os.environ.pop("AID_BACKUP_API_KEY", None)
    from app.agent import OpenAICompatible
    model = OpenAICompatible()
    model_name = args.model or os.environ.get("AID_MODEL", "gemini-3.8-flash") + " (+fallbacks)"
    results, stopped_at = _run_all(items, db, model, args.split)
    if not results:
        raise SystemExit("No question got a real answer, so there is no score. Try again later.")
    _print_summary(results, model_name, stopped_at)
    _save(results, model_name, args.split, stopped_at)


if __name__ == "__main__":
    main()
