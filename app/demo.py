"""Demo mode: works with NO API key.

The example questions have hand-written, reviewed SQL. The answers are still
computed live from the database, so the numbers are always real. These same
queries double as "golden" examples for the evaluation set.
"""
from __future__ import annotations

import time
from typing import Callable, Iterator

from app.agent import final_event
from app.db import QueryResult, SafeDB
from app.knowledge import search_docs


def _n(v: float, d: int = 1) -> str:
    return f"{v:,.{d}f}"


def a_top_rice(r: QueryResult) -> str:
    top = r.rows[0]
    rest = ", ".join(f"{x[0]} ({_n(x[1])})" for x in r.rows[1:])
    return (f"In 2024-25, {top[0]} produced the most rice: {_n(top[1])} million tonnes. "
            f"Next came {rest}, all in million tonnes.")


def a_punjab(r: QueryResult) -> str:
    first, last = r.rows[0], r.rows[-1]
    ch = 100 * (last[1] - first[1]) / first[1]
    peak = max(r.rows, key=lambda x: x[1])
    return (f"Punjab produced {_n(first[1])} thousand tonnes of rice in {first[0]} and {_n(last[1])} thousand tonnes "
            f"in {last[0]}, a change of {ch:+.0f}%. The highest year was {peak[0]} ({_n(peak[1])} thousand tonnes).")


def a_odisha(r: QueryResult) -> str:
    vals = [x[1] for x in r.rows]
    lo, hi = min(r.rows, key=lambda x: x[1]), max(r.rows, key=lambda x: x[1])
    return (f"Between {r.rows[0][0]} and {r.rows[-1][0]}, Odisha's annual rainfall averaged {_n(sum(vals) / len(vals), 0)} mm. "
            f"The wettest year was {hi[0]} ({_n(hi[1], 0)} mm) and the driest was {lo[0]} ({_n(lo[1], 0)} mm).")


def a_beds(r: QueryResult) -> str:
    top, low = r.rows[0], r.rows[-1]
    return (f"As on 31 Dec 2022, {top[0]} had the most government hospital beds per lakh people ({_n(top[1])}), "
            f"and {low[0]} had the fewest ({_n(low[1])}). Only government hospitals are counted; private beds are not included. "
            f"Population is the NCRB 2022 projection.")


def a_literacy(r: QueryResult) -> str:
    xs = [x[1] for x in r.rows]
    ys = [x[2] for x in r.rows]
    n = len(xs)
    mx, my = sum(xs) / n, sum(ys) / n
    cov = sum((a - mx) * (b - my) for a, b in zip(xs, ys))
    corr = cov / ((sum((a - mx) ** 2 for a in xs) * sum((b - my) ** 2 for b in ys)) ** 0.5)
    word = "fewer" if corr < 0 else "more"
    strength = "a strong" if abs(corr) > 0.6 else "a moderate" if abs(corr) > 0.3 else "a weak"
    return (f"Across {n} states, there is {strength} relationship (correlation {corr:+.2f}): states with higher 2011 literacy "
            f"tend to have {word} students per teacher in 2024-25. This compares a 2011 baseline with recent school data, "
            f"so it shows a pattern, not a cause. Andhra Pradesh, Telangana, Jammu and Kashmir and Ladakh are left out because their borders changed after 2011.")


def a_ptr(r: QueryResult) -> str:
    a, b, c = r.rows[:3]
    worst = f"{a[0]} ({_n(a[1], 0)} students per teacher), {b[0]} ({_n(b[1], 0)}) and {c[0]} ({_n(c[1], 0)})"
    return ("The pupil-teacher ratio (PTR) is the average number of students per teacher; lower means more attention per student. "
            "UDISE+ reports it for four school stages, and the RTE Act sets norms of 30:1 for primary and 35:1 for upper primary. "
            f"In 2024-25 the highest secondary-stage PTRs were in {worst}.")


def a_measles(r: QueryResult) -> str:
    names = ", ".join(f"{x[0]} ({_n(x[1])}%)" for x in r.rows[:3])
    return (f"The lowest measles vaccination coverage among children aged 12-23 months (NFHS-5, 2019-21) was in {names}.")


EXAMPLES: list[dict] = [
    {"id": "top-rice", "question": "Which 5 states produced the most rice in 2024-25?",
     "sql": """SELECT s.state_name AS state, round(r.production_thousand_tonnes / 1000, 2) AS million_tonnes
FROM rice_production r JOIN states s USING (state_id)
WHERE r.crop_year = '2024-25'
ORDER BY million_tonnes DESC LIMIT 5""",
     "chart": {"type": "bar", "x": "state", "y": ["million_tonnes"], "title": "Rice production 2024-25 (million tonnes)"},
     "sources": ["rice_production"], "answer": a_top_rice},
    {"id": "punjab-rice", "question": "How has Punjab's rice production changed since 2004-05?",
     "sql": """SELECT crop_year, production_thousand_tonnes
FROM rice_production WHERE state_id = 'PB' ORDER BY start_year""",
     "chart": {"type": "line", "x": "crop_year", "y": ["production_thousand_tonnes"], "title": "Punjab rice production (thousand tonnes)"},
     "sources": ["rice_production"], "answer": a_punjab},
    {"id": "odisha-rain", "question": "How did Odisha's rainfall change from 2010 to 2024?",
     "sql": """SELECT year, rainfall_mm FROM rainfall_state
WHERE state_id = 'OR' AND year BETWEEN 2010 AND 2024 ORDER BY year""",
     "chart": {"type": "line", "x": "year", "y": ["rainfall_mm"], "title": "Odisha annual rainfall (mm)"},
     "sources": ["rainfall"], "answer": a_odisha},
    {"id": "beds-per-lakh", "question": "Which states have the most government hospital beds per lakh people?",
     "sql": """SELECT s.state_name AS state, round(b.govt_beds_total / p.population_lakh, 1) AS beds_per_lakh
FROM hospital_beds b JOIN population_2022 p USING (state_id) JOIN states s USING (state_id)
WHERE b.govt_beds_total IS NOT NULL
ORDER BY beds_per_lakh DESC""",
     "chart": {"type": "bar", "x": "state", "y": ["beds_per_lakh"], "title": "Government beds per lakh people (2022)"},
     "sources": ["hospital_beds", "population_2022"], "answer": a_beds},
    {"id": "literacy-teachers", "question": "Do states with higher literacy have fewer students per teacher?",
     "sql": """SELECT s.state_name AS state, c.literacy_rate_pct, round(e.enrolment / e.teachers, 1) AS students_per_teacher
FROM census_2011 c JOIN education e USING (state_id) JOIN states s USING (state_id)
WHERE e.academic_year = '2024-25'
  AND c.boundary_note IS NULL  -- skip AP and J&K: their 2011 borders differ from today
ORDER BY c.literacy_rate_pct DESC""",
     "chart": {"type": "scatter", "x": "literacy_rate_pct", "y": ["students_per_teacher"], "title": "Literacy 2011 vs students per teacher 2024-25"},
     "sources": ["census_2011", "education"], "answer": a_literacy},
    {"id": "measles-low", "question": "Which states have the lowest child measles vaccination coverage?",
     "sql": """SELECT s.state_name AS state, v.pct_measles
FROM vaccination v JOIN states s USING (state_id)
ORDER BY v.pct_measles ASC LIMIT 10""",
     "chart": {"type": "bar", "x": "state", "y": ["pct_measles"], "title": "Measles vaccination, % of children 12-23 months (NFHS-5)"},
     "sources": ["vaccination"], "answer": a_measles},
    {"id": "ptr-meaning", "question": "What is pupil-teacher ratio, and which states have the highest at secondary level?",
     "docs_query": "pupil teacher ratio meaning",
     "sql": """SELECT s.state_name AS state, e.ptr_secondary
FROM education e JOIN states s USING (state_id)
WHERE e.academic_year = '2024-25'
ORDER BY e.ptr_secondary DESC LIMIT 10""",
     "chart": {"type": "bar", "x": "state", "y": ["ptr_secondary"], "title": "Secondary pupil-teacher ratio, 2024-25 (UDISE+)"},
     "sources": ["education"], "docs": ["Pupil-teacher ratio (PTR)"], "answer": a_ptr},
]

BY_ID = {e["id"]: e for e in EXAMPLES}
BY_QUESTION = {e["question"].lower(): e for e in EXAMPLES}


def find_example(question: str) -> dict | None:
    return BY_QUESTION.get(question.strip().lower())


def run_demo(ex: dict, db: SafeDB) -> Iterator[dict]:
    started = time.time()
    yield {"type": "step", "label": "Reading your question"}
    if ex.get("docs_query"):
        hits = search_docs(ex["docs_query"])
        yield {"type": "docs", "query": ex["docs_query"], "titles": [h["title"] for h in hits]}
    yield {"type": "step", "label": "Choosing tables: " + ", ".join(ex["sources"])}
    yield {"type": "sql", "sql": ex["sql"], "purpose": "Reviewed query for this example"}
    res = db.query(ex["sql"])
    yield {"type": "rows", "count": len(res.rows), "columns": res.columns}
    yield {"type": "step", "label": "Writing the answer"}
    answer: Callable[[QueryResult], str] = ex["answer"]
    ev = final_event(db, {"answer": answer(res), "sql": ex["sql"], "chart": ex["chart"], "sources": ex["sources"],
                          "docs": ex.get("docs", [])}, started)
    ev["mode"] = "demo"
    yield ev
