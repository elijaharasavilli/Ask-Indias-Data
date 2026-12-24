"""The 105 test questions, open for everyone: the question, the query checked by hand and the true answer from the database.

The scores are the ones of the last full test (evals/scoreboard.yaml), not something computed for the page.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import yaml

from app.db import SafeDB

FOLDER = Path(__file__).resolve().parent.parent / "evals"


@lru_cache(maxsize=1)
def load() -> list[dict]:
    raw = yaml.safe_load((FOLDER / "questions.yaml").read_text(encoding="utf-8"))
    return [{"id": x["id"], "set": x.get("split") or "dev", "question": x["q"], "kind": x["category"], "sql": x.get("golden") or "",
             "refuse": x.get("expect") == "refuse", "note": x.get("note") or "",
             "words": [str(w) for w in ([x["expect_text"]] if isinstance(x.get("expect_text"), str) else x.get("expect_text") or [])]} for x in raw]


@lru_cache(maxsize=1)
def scoreboard() -> dict:
    return yaml.safe_load((FOLDER / "scoreboard.yaml").read_text(encoding="utf-8"))


def overview() -> dict:
    return {"scoreboard": scoreboard(), "questions": [{k: q[k] for k in ("id", "set", "question", "kind", "refuse")} for q in load()]}


def truth(db: SafeDB, qid: str) -> dict | None:
    q = next((x for x in load() if x["id"] == qid), None)
    if q is None:
        return None
    table = None
    if q["sql"]:
        r = db.query(q["sql"])
        table = {"columns": r.columns, "rows": r.rows}
    return {**q, "table": table}
