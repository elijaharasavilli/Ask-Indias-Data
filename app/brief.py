"""One page about one state, made only from the official tables. No AI writes any number or sentence here.

Every line is one reviewed query. The page shows the query, the source, the rank among the states that have data, and the
middle value of all states, so a reader can judge the number. Data that does not exist is said, not filled in.
"""
from __future__ import annotations

import re
import time
from functools import lru_cache
from statistics import median

from app.agent import source_list
from app.db import SafeDB

# id, heading, unit, better (high/low/none), period, table, decimals, note, query -> (state_id, value)
LINES: list[dict] = [
    {"id": "population", "group": "People", "label": "Population", "unit": "lakh people", "better": "none", "period": "2022 (projection)",
     "source": "population_2022", "d": 0, "sql": "SELECT state_id, population_lakh AS value FROM population_2022"},
    {"id": "literacy", "group": "People", "label": "Literacy, age 7 and above", "unit": "%", "better": "high", "period": "Census 2011",
     "source": "census_2011", "d": 1, "sql": "SELECT state_id, literacy_rate_pct AS value FROM census_2011"},
    {"id": "sex-ratio", "group": "People", "label": "Girls per 1,000 boys, age 0 to 6", "unit": "", "better": "high", "period": "Census 2011",
     "source": "census_2011", "d": 0, "sql": "SELECT state_id, child_sex_ratio AS value FROM census_2011"},
    {"id": "beds", "group": "Health", "label": "Government hospital beds per lakh people", "unit": "", "better": "high", "period": "31 Dec 2022",
     "source": "hospital_beds", "also": ["population_2022"], "d": 0, "note": "Private hospitals are not counted.",
     "sql": "SELECT b.state_id, b.govt_beds_total / p.population_lakh AS value FROM hospital_beds b JOIN population_2022 p USING (state_id)"},
    {"id": "measles", "group": "Health", "label": "Children with the measles vaccine, 12 to 23 months", "unit": "%", "better": "high",
     "period": "NFHS-5 (2019-21)", "source": "vaccination", "d": 1, "sql": "SELECT state_id, pct_measles AS value FROM vaccination"},
    {"id": "ptr", "group": "Schools", "label": "Students per teacher, secondary stage", "unit": "", "better": "low", "period": "{latest_school}",
     "source": "education", "d": 0,
     "sql": "SELECT state_id, ptr_secondary AS value FROM education WHERE start_year = (SELECT max(start_year) FROM education)"},
    {"id": "students", "group": "Schools", "label": "Students in school", "unit": "lakh", "better": "none", "period": "{latest_school}",
     "source": "education", "d": 1,
     "sql": "SELECT state_id, enrolment / 100000 AS value FROM education WHERE start_year = (SELECT max(start_year) FROM education)"},
    {"id": "rice", "group": "Farming and rain", "label": "Rice production", "unit": "lakh tonnes", "better": "none", "period": "{latest_crop}",
     "source": "rice_production", "d": 1,
     "sql": "SELECT state_id, production_thousand_tonnes / 100 AS value FROM rice_production "
            "WHERE start_year = (SELECT max(start_year) FROM rice_production)"},
    {"id": "rain", "group": "Farming and rain", "label": "Rainfall in a normal year", "unit": "mm", "better": "none", "period": "average 2000 to 2024",
     "source": "rainfall", "d": 0,
     "sql": "SELECT state_id, avg(rainfall_mm) AS value FROM rainfall_state GROUP BY state_id",
     "missing": "The weather office reports this state in parts or together with a neighbour, so there is no single number."},
]

SERIES = [
    {"id": "rice", "title": "Rice, lakh tonnes", "d": 1, "source": "rice_production",
     "sql": "SELECT crop_year AS period, production_thousand_tonnes / 100 AS value FROM rice_production WHERE state_id = ? "
            "AND production_thousand_tonnes IS NOT NULL ORDER BY start_year"},
    {"id": "rain", "title": "Rain, mm a year", "d": 0, "source": "rainfall",
     "sql": "SELECT CAST(year AS VARCHAR) AS period, rainfall_mm AS value FROM rainfall_state WHERE state_id = ? "
            "AND rainfall_mm IS NOT NULL ORDER BY year"},
    {"id": "ptr", "title": "Students per teacher, secondary", "d": 0, "source": "education",
     "sql": "SELECT academic_year AS period, ptr_secondary AS value FROM education WHERE state_id = ? ORDER BY start_year"},
]


def num(v: float, d: int) -> str:
    return f"{v:,.{d}f}"


def states(db: SafeDB) -> list[dict]:
    return [{"id": r[0], "name": r[1]} for r in db.query("SELECT state_id, state_name FROM states ORDER BY state_name").rows]


@lru_cache(maxsize=2)
def _periods(db: SafeDB) -> dict[str, str]:
    one = lambda sql: db.query(sql).rows[0][0]  # noqa: E731
    return {"latest_school": one("SELECT arg_max(academic_year, start_year) FROM education"),
            "latest_crop": one("SELECT arg_max(crop_year, start_year) FROM rice_production")}


def _line(db: SafeDB, spec: dict, state_id: str) -> dict:
    values = {r[0]: r[1] for r in db.query(spec["sql"]).rows if r[1] is not None}
    period = spec["period"].format(**_periods(db))
    out = {"id": spec["id"], "group": spec["group"], "label": spec["label"], "unit": spec["unit"], "period": period, "better": spec["better"],
           "source": spec["source"], "sql": spec["sql"], "note": spec.get("note", ""), "of": len(values)}
    mine = values.get(state_id)
    if mine is None:
        missing = spec.get("missing") or ("This state was not separate in 2011." if spec["source"] == "census_2011"
                                          else "The source has no number for this state.")
        return {**out, "value": None, "text": "No data", "note": missing}
    # equal values share a rank; ranks are only words like "good" or "bad" when the measure has a better side
    rank = 1 + sum((v < mine) if spec["better"] == "low" else (v > mine) for v in values.values())
    mid = median(values.values())
    if spec["source"] == "census_2011" and state_id in ("AP", "JK"):
        out["note"] = "2011 borders: this includes " + ("today's Telangana." if state_id == "AP" else "today's Ladakh.")
    return {**out, "value": mine, "text": num(mine, spec["d"]), "rank": rank, "middle": num(mid, spec["d"]),
            "position": sorted(round(v, 4) for v in values.values()), "place": _place(spec, rank, len(values))}


def _place(spec: dict, rank: int, n: int) -> str:
    if spec["better"] == "none":
        return "largest" if rank == 1 else "smallest" if rank == n else f"{_nth(rank)} largest"
    return "best" if rank == 1 else "last" if rank == n else _nth(rank)


def _nth(n: int) -> str:
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def _change(points: list[list], d: int) -> str:
    """A plain sentence about the first and the last three years: one dry or wet year alone would mislead."""
    if len(points) < 8:
        a, b = points[0], points[-1]
        return f"{num(a[1], d)} in {a[0]}, {num(b[1], d)} in {b[0]}."
    first, last = (sum(p[1] for p in part) / 3 for part in (points[:3], points[-3:]))
    if max(first, last) < 5:
        d = 2
    if first == 0:
        return f"Average of the last three years: {num(last, d)}."
    pct = 100 * (last - first) / first
    return (f"Average of the first three years {num(first, d)}, of the last three years {num(last, d)}: "
            + ("almost no change." if abs(pct) < 3 else f"{'up' if pct > 0 else 'down'} {abs(pct):.0f}%."))


def brief(db: SafeDB, state_id: str) -> dict | None:
    name = next((s["name"] for s in states(db) if s["id"] == state_id), None)
    if name is None:
        return None
    lines = [_line(db, s, state_id) for s in LINES]
    charts = []
    for s in SERIES:
        pts = [[r[0], r[1]] for r in db.query(s["sql"], params=[state_id]).rows]
        why = ""
        if s["id"] == "rice" and state_id == "AP":  # until 2009-10 the source counts Telangana inside Andhra Pradesh
            pts = [p for p in pts if p[0] >= "2010-11"]
            why = " Starts in 2010-11, because earlier years include Telangana."
        if len(pts) >= 3 and any(p[1] for p in pts):
            charts.append({"id": s["id"], "title": s["title"], "source": s["source"], "points": pts, "text": _change(pts, s["d"]) + why})
    ranked = [x for x in lines if x["value"] is not None and x["better"] != "none"]
    share = lambda x: (x["rank"] - 1) / max(x["of"] - 1, 1)  # noqa: E731 - 0 is the best state, 1 the last
    strong = sorted((x for x in ranked if share(x) <= 1 / 3), key=share)[:2]
    weak = sorted((x for x in ranked if share(x) >= 2 / 3), key=share, reverse=True)[:2]
    used = {t for x in LINES for t in (x["source"], *x.get("also", []))}
    return {"id": state_id, "name": name, "lines": lines, "charts": charts, "strong": [_say(x) for x in strong], "weak": [_say(x) for x in weak],
            "sources": source_list(db, sorted(used))}


def _say(x: dict) -> str:
    unit = "%" if x["unit"] == "%" else f" {x['unit']}" if x["unit"] else ""
    return f"{x['label']}: {x['text']}{unit}, {x['place']} of {x['of']} states, {x['period']}."


# ---- "Give me a brief on Odisha" typed as a question
ASKS = re.compile(r"\b(brief|one[- ]page|profile|overview|summary|summarise|summarize|report)\b", re.I)
OTHER = {"orissa": "OR", "uttaranchal": "UT", "pondicherry": "PY", "j&k": "JK", "jammu & kashmir": "JK", "andaman": "AN", "ap": "AP"}
FILLER = re.compile(r"\b(please|can|could|you|give|me|make|show|write|create|get|a|an|the|short|quick|full|state|page|one|on|of|about|for|in|and|"
                    r"brief|profile|overview|summary|summarise|summarize|report)\b", re.I)


def asked_for(question: str, db: SafeDB) -> str | None:
    """The state, only when the question is just 'a brief on <one state>'. 'Summary of rice in Punjab' stays a question for the agent."""
    if not ASKS.search(question):
        return None
    text = question.lower()
    names = {**{s["name"].lower(): s["id"] for s in states(db)}, **OTHER}
    found = ""
    for name in sorted(names, key=len, reverse=True):
        if re.search(rf"\b{re.escape(name)}\b", text):
            found = name
            break
    if not found:
        return None
    rest = re.sub(r"[^a-z&]+", " ", FILLER.sub(" ", re.sub(rf"\b{re.escape(found)}\b", " ", text))).replace("&", " ").strip()
    return names[found] if not rest else None


def run_brief(state_id: str, db: SafeDB):
    """The same event stream as a normal question, so the page needs nothing special to show it."""
    started = time.time()
    yield {"type": "step", "label": "Making the state brief from reviewed queries"}
    b = brief(db, state_id)
    rows = [[x["label"], round(x["value"], 1), x["unit"], x["period"], f"{x['rank']} of {x['of']}"] for x in b["lines"] if x["value"] is not None]
    yield {"type": "rows", "count": len(rows), "columns": ["measure", "value", "unit", "period", "rank"]}
    parts = [f"{b['name']} in one page."]
    if b["strong"]:
        parts.append("Among the best: " + " ".join(b["strong"]))
    if b["weak"]:
        parts.append("Among the last: " + " ".join(b["weak"]))
    parts.append("Open the full brief for the charts, the middle value of all states and the queries.")
    yield {"type": "answer", "answer": " ".join(parts), "sql": "\n\n".join(f"-- {x['label']}\n{x['sql']}" for x in LINES),
           "table": {"columns": ["measure", "value", "unit", "period", "rank"], "rows": rows, "truncated": False}, "chart": {"type": "none"},
           "sources": b["sources"], "references": [], "seconds": round(time.time() - started, 1), "mode": "demo", "brief": state_id}
