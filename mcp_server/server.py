"""India Data MCP server: AID's official Indian datasets as tools for any AI assistant.

Claude, ChatGPT, Cursor, VS Code or any MCP client can call these tools to answer questions
with real government numbers instead of guessing. Everything is read-only and goes
through the same 4 safety layers as AID (app/db.py).

Tools (11)
  list_datasets       what data exists, with periods, units and sources
  describe_dataset    columns, notes and sample rows of one table
  find_state          any spelling, typo or Indian-script name ("TAMILNADU", "Telengana", "తెలంగాణ") -> state code
  run_sql             one safe, read-only SELECT on the DuckDB database
  compare_states      19 ready-made metrics for chosen states or a top-N ranking          [interactive chart]
  state_profile       the key numbers for one state across all datasets, each with its period and rank
  state_trend         a metric over the years for up to 8 states, with change, growth rate, peak   [interactive chart]
  check_fact          verdict on a claim: a number, "A more than B", "highest", "top 5"
  search_definitions  definitions and caveats from AID's knowledge base (BM25 search)
  make_chart          a chart from any safe query (interactive in Claude, Vega-Lite spec for others) [interactive chart]
  about_server        version, data periods, limits and usage numbers
Prompts: state_report, compare_two_states, check_claim, trend_story
Resources: aid://schema, aid://sources, aid://metrics, ui://india-data/chart.html (the chart app)
"""
from __future__ import annotations

import os
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

from mcp.server.apps import Apps, ResourceCsp
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import Icon, ToolAnnotations

from app.catalog import RULES, TABLE_NOTES, schema_text
from app.knowledge import search_docs
from mcp_server import telemetry
from mcp_server.data import (
    METRICS,
    SERIES,
    DataError,
    db,
    metric_notes,
    metric_values,
    rank_of,
    resolve_state,
    row_counts,
    safe_query,
    series_points,
    sources,
    states,
    tables_in,
    trend_summary,
)
from mcp_server.data import table as as_table

__all__ = ["mcp", "METRICS", "SERIES", "resolve_state", "tables_in", "VERSION", "INSTRUCTIONS"]

VERSION = "1.0.0"
MAX_ROWS = int(os.environ.get("AID_MCP_MAX_ROWS", "200"))
READ_ONLY = ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False)
CHART_URI = "ui://india-data/chart.html"
CHART_HTML = (Path(__file__).parent / "ui" / "chart.html").read_text(encoding="utf-8")
ICON = Icon(src="data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCA2NCA2NCI+"
                "PHJlY3Qgd2lkdGg9IjY0IiBoZWlnaHQ9IjY0IiByeD0iMTQiIGZpbGw9IiMxZjNhNWYiLz48cmVjdCB4PSIxMiIgeT0iMzQiIHdpZHRoPSI4Ii"
                "BoZWlnaHQ9IjE4IiByeD0iMiIgZmlsbD0iI2ZmOTkzMyIvPjxyZWN0IHg9IjI4IiB5PSIyMiIgd2lkdGg9IjgiIGhlaWdodD0iMzAiIHJ4PSIy"
                "IiBmaWxsPSIjZmZmIi8+PHJlY3QgeD0iNDQiIHk9IjEyIiB3aWR0aD0iOCIgaGVpZ2h0PSI0MCIgcng9IjIiIGZpbGw9IiMxMzg4MDgiLz48L3N2Zz4=",
            mime_type="image/svg+xml")

MetricName = Literal[tuple(METRICS)]  # type: ignore[valid-type]
SeriesName = Literal[tuple(SERIES)]  # type: ignore[valid-type]

INSTRUCTIONS = """This server holds official Indian government statistics (RBI Handbook, UDISE+, NFHS-5,
Census 2011, NCRB, IMD) cleaned into one read-only DuckDB database. Use it whenever a question needs
real numbers about Indian states and union territories.
How to work:
1. If unsure what exists, call list_datasets. Before writing SQL for a table, call describe_dataset.
2. For common comparisons use compare_states or state_profile; for change over the years use state_trend;
   to check a claim (a WhatsApp forward, a speech, a headline) use check_fact. They already handle units and periods.
3. For anything else write ONE SELECT for run_sql. Join on state_id; show state_name from the states table.
4. Always tell the user the period and the source of each number (every tool returns them).
5. If the data cannot answer the question, say so. Never invent numbers.
6. Answer in the user's language. State names may be typed in Hindi, Telugu or Tamil script: find_state understands them.
""" + RULES


@contextmanager
def fixable():
    """Turn data problems into tool errors the AI can read and fix (instead of a crash)."""
    try:
        yield
    except DataError as e:
        raise ToolError(str(e)) from e


def _names(ids: list[str]) -> list[str]:
    s = states()
    return [s.get(i, i) for i in ids]


# ---------------------------------------------------------------- charts (MCP Apps)
apps = Apps()
apps.add_html_resource(CHART_URI, CHART_HTML, name="chart", title="India Data chart",
                       description="Interactive bar and line charts for India Data results.",
                       csp=ResourceCsp(), prefers_border=True)


def _bar_chart(title: str, unit: str, rows: list[dict], period: str, srcs: list[dict], note: str = "",
               highlight: list[str] | None = None, switch: dict | None = None) -> dict:
    return {"kind": "bar", "title": title, "unit": unit, "period": period, "note": note, "sources": srcs,
            "highlight": highlight or [], "switch": switch,
            "series": [{"name": unit, "points": [{"x": r["state_name"], "y": r["value"], "rank": r.get("rank"),
                                                   "period": r.get("period")} for r in rows]}]}


def _vega_lite(rows: list[dict], x: str, y: str, kind: str, title: str) -> dict:
    enc: dict[str, Any] = {"x": {"field": x, "type": "quantitative" if kind == "point" else "ordinal",
                                 "sort": None if kind == "line" else "-y"},
                           "y": {"field": y, "type": "quantitative"},
                           "tooltip": [{"field": c} for c in (rows[0].keys() if rows else [x, y])]}
    return {"$schema": "https://vega.github.io/schema/vega-lite/v5.json", "title": title,
            "mark": {"type": kind, "tooltip": True}, "encoding": enc, "data": {"values": rows}}


@apps.tool(resource_uri=CHART_URI, name="compare_states", title="Compare states", annotations=READ_ONLY,
           structured_output=True)
def compare_states(metric: MetricName, states: list[str] | None = None, top: int = 0,
                   order: Literal["highest", "lowest"] = "highest") -> dict[str, Any]:
    """Compare states on a ready-made metric with the right unit and period (shown as an interactive chart in Claude).
    Give `states` (any spellings, up to 36) to compare those states, or leave it empty and set `top` (e.g. 5)
    for a ranking of all states (default 10). `order` picks highest or lowest first.
    Metrics: rice_production, rainfall_mm, schools, enrolment, teachers, students_per_teacher, ptr_secondary,
    govt_hospitals, govt_beds_total, govt_beds_per_lakh, measles/bcg/penta_dpt_vaccination_pct,
    population_lakh_2022, literacy_rate_2011, female_literacy_rate_2011, sex_ratio_2011, child_sex_ratio_2011."""
    chosen = states
    m = METRICS[metric]
    vals = metric_values(metric)
    names = _state_names()
    with fixable():
        if chosen:
            ids = list(dict.fromkeys(resolve_state(s) for s in chosen[:36]))
        else:
            ids = sorted(vals, key=lambda s: vals[s][0], reverse=(order == "highest"))
            ids = ids[: max(1, min(int(top) or 10, 36))]
    rows, missing = [], []
    for sid in ids:
        if sid in vals:
            v, period = vals[sid]
            rows.append({"state_id": sid, "state_name": names.get(sid, sid), "value": v, "period": period})
        else:
            missing.append(names.get(sid, sid))
    if chosen:
        rows.sort(key=lambda r: r["value"], reverse=(order == "highest"))
    for i, r in enumerate(rows, 1):
        rk, n = rank_of(metric, r["state_id"])
        r["rank"] = i
        r["rank_all_states"] = f"{rk} of {n} (1 = highest)"
    note = metric_notes(metric, missing)
    period = ", ".join(sorted({r["period"] for r in rows}))
    srcs = sources(m["tables"])
    switch = {"current": metric, "metrics": {k: v["label"] for k, v in METRICS.items()}, "order": order,
              "top": None if chosen else len(rows), "fixed_states": [r["state_id"] for r in rows] if chosen else None}
    title = m["label"] + (f": top {len(rows)}" if not chosen and order == "highest" else
                          f": lowest {len(rows)}" if not chosen else "")
    return {"metric": metric, "label": m["label"], "unit": m["unit"], "rows": rows, "note": note, "sources": srcs,
            "chart": _bar_chart(title, m["unit"], rows, period, srcs, note, switch=switch)}


@apps.tool(resource_uri=CHART_URI, name="state_trend", title="State trend over the years", annotations=READ_ONLY,
           structured_output=True)
def state_trend(series: SeriesName, states: list[str], from_year: int = 0, to_year: int = 0) -> dict[str, Any]:
    """How a number changed over the years for 1 to 8 states (shown as an interactive line chart in Claude).
    Series: rice_production (crop years 2004-05 to 2024-25), rainfall_mm (2000-2024, only states covered by one
    IMD subdivision), schools, enrolment, teachers, students_per_teacher, ptr_secondary (academic years 2021-22
    to 2025-26). Optional from_year / to_year (first year of the crop/academic year, e.g. 2010).
    Returns every point plus first, last, change, % change, yearly growth rate (CAGR), peak and lowest year."""
    s = SERIES[series]
    if not states:
        raise ToolError("Give 1 to 8 states, e.g. [\"Punjab\", \"Andhra Pradesh\"]. Use compare_states for a ranking.")
    with fixable():
        ids = list(dict.fromkeys(resolve_state(x) for x in states))[:8]
    pts = series_points(series, ids, int(from_year or 0), int(to_year or 0))
    names = _state_names()
    out, missing, notes = [], [], []
    for sid in ids:
        if not pts[sid]:
            missing.append(names[sid])
            continue
        out.append({"state_id": sid, "state_name": names[sid], "points": pts[sid], "summary": trend_summary(pts[sid])})
    if missing:
        notes.append(f"No data for: {', '.join(missing)} in this range.")
        if series == "rainfall_mm":
            notes.append("Rainfall is published per IMD subdivision; states spread over several subdivisions are not in "
                         "this series. Use run_sql on the rainfall table for their subdivisions.")
    if series == "rice_production" and "TG" in ids:
        notes.append("Telangana's rice numbers start in 2010-11 (before that it was part of Andhra Pradesh), so "
                     "Andhra Pradesh's earlier numbers include Telangana.")
    if series.startswith(("schools", "enrolment", "teachers", "students", "ptr")):
        notes.append("UDISE+ academic years; 2021-22 onward uses the same method, so years compare fairly.")
    srcs = sources(s["tables"])
    yrs = [p["period"] for o in out for p in o["points"]]
    period = f"{min(yrs)} to {max(yrs)}" if yrs else ""
    chart = {"kind": "line", "title": s["label"], "unit": s["unit"], "period": period, "note": " ".join(notes),
             "sources": srcs, "series": [{"name": o["state_name"], "points": [{"x": p["period"], "y": p["value"]}
                                                                               for p in o["points"]]} for o in out]}
    return {"series": series, "label": s["label"], "unit": s["unit"], "period": period, "states": out,
            "note": " ".join(notes), "sources": srcs, "chart": chart}


@apps.tool(resource_uri=CHART_URI, name="make_chart", title="Make a chart", annotations=READ_ONLY, structured_output=True)
def make_chart(sql: str, x: str, y: str, kind: Literal["bar", "line", "point"] = "bar", title: str = "",
               series_column: str = "") -> dict[str, Any]:
    """Run a safe SELECT and draw it: an interactive chart in Claude, plus a Vega-Lite spec for other apps.
    `x` and `y` must be column names in the result. Use bar for rankings, line for trends over years.
    For several lines in one chart, return a column with the state name and give it as `series_column`."""
    with fixable():
        res = safe_query(sql, MAX_ROWS)
    for col in [x, y] + ([series_column] if series_column else []):
        if col not in res.columns:
            raise ToolError(f"Column {col!r} is not in the result. Columns: {', '.join(res.columns)}")
    rows = [dict(zip(res.columns, r, strict=True)) for r in res.rows]
    bad = [r[y] for r in rows if r[y] is not None and not isinstance(r[y], (int, float))]
    if bad:
        raise ToolError(f"Column {y!r} must be numbers to draw a chart (found {bad[0]!r}).")
    title = title or f"{y} by {x}"
    srcs = sources(tables_in(res.sql))
    if series_column or kind == "line":
        groups: dict[str, list] = {}
        for r in rows:
            if r[y] is not None:
                groups.setdefault(str(r[series_column]) if series_column else y, []).append({"x": str(r[x]), "y": r[y]})
        chart = {"kind": "line", "title": title, "unit": y, "sources": srcs,
                 "series": [{"name": k, "points": v} for k, v in groups.items()]}
    else:
        pts = [{"x": str(r[x]), "y": r[y]} for r in rows if r[y] is not None]
        if kind == "bar":
            pts.sort(key=lambda p: -p["y"])
        chart = {"kind": "bar", "title": title, "unit": y, "sources": srcs, "series": [{"name": y, "points": pts}]}
    spec = _vega_lite(rows, x, y, kind, title)
    if series_column:
        spec["encoding"]["color"] = {"field": series_column, "type": "nominal"}
    return {"vega_lite": spec, **as_table(res), "sql": res.sql, "sources": srcs, "chart": chart}


# ---------------------------------------------------------------- the server
mcp = MCPServer(
    name="india-data",
    title="India Data (AID)",
    description="Official Indian government statistics (RBI, UDISE+, NFHS-5, Census 2011, NCRB, IMD) as safe, "
                "read-only tools, with interactive charts and fact-checking.",
    instructions=INSTRUCTIONS,
    website_url="https://github.com/elijaharasavilli/Ask-Indias-Data",
    icons=[ICON],
    version=VERSION,
    extensions=[apps],
    middleware=[telemetry.middleware],
)


@lru_cache(maxsize=1)
def _state_names() -> dict[str, str]:
    return dict(states())


@mcp.tool(title="List datasets", annotations=READ_ONLY, structured_output=True)
def list_datasets() -> dict[str, Any]:
    """List every table in the India Data database with its row count, what it contains, units, period and source.
    Call this first if you are not sure which data exists."""
    srcs = {s["table_name"]: s for s in sources(list(TABLE_NOTES))}
    out = []
    for t, n in row_counts().items():
        s = srcs.get(t) or srcs.get("rainfall" if t == "rainfall_state" else "")
        out.append({"table": t, "rows": n, "about": TABLE_NOTES.get(t, ""),
                    "source": s["title"] if s else None, "units": s["units"] if s else None})
    return {"tables": out, "ready_made_metrics": list(METRICS), "trend_series": list(SERIES), "rules": RULES.strip()}


@mcp.tool(title="Describe a dataset", annotations=READ_ONLY, structured_output=True)
def describe_dataset(table: str, sample_rows: int = 5) -> dict[str, Any]:
    """Columns, types, notes, source and a few sample rows of one table (e.g. "education").
    Use before writing SQL for it."""
    d = db()
    tables = d.tables()
    if table not in tables:
        raise ToolError(f"No table named {table!r}. Tables: {', '.join(tables)}")
    n = max(0, min(int(sample_rows), 20))
    sample = d.query(f"SELECT * FROM {table} LIMIT {n}") if n else None  # name checked against the real list
    return {"table": table, "about": TABLE_NOTES.get(table, ""),
            "columns": [{"name": c, "type": ty} for c, ty in d.columns(table)],
            "sample": as_table(sample) if sample else None, "sources": sources(tables_in(table))}


@mcp.tool(title="Find a state", annotations=READ_ONLY, structured_output=True)
def find_state(text: str = "") -> dict[str, Any]:
    """Turn any state spelling, short form, typo or Indian-script name ("TAMILNADU", "Orissa", "tg", "Telengana",
    "తెలంగాణ", "तमिलनाडु") into its state_id code. With empty text, lists all 36 states and union territories."""
    names = _state_names()
    if not text.strip():
        return {"states": [{"state_id": k, "state_name": v} for k, v in names.items()]}
    with fixable():
        sid = resolve_state(text)
    return {"state_id": sid, "state_name": names[sid]}


@mcp.tool(title="Run a safe SQL query", annotations=READ_ONLY, structured_output=True)
def run_sql(sql: str) -> dict[str, Any]:
    """Run ONE read-only SELECT (DuckDB SQL) on the India Data database and get the rows back, plus the
    sources of the tables used. At most 200 rows; queries over 5 seconds are stopped.
    Join on state_id and take names from the states table. Check units and periods in describe_dataset."""
    with fixable():
        res = safe_query(sql, MAX_ROWS)
    return {**as_table(res), "sql": res.sql, "sources": sources(tables_in(res.sql))}


@mcp.tool(title="State profile", annotations=READ_ONLY, structured_output=True)
def state_profile(state: str) -> dict[str, Any]:
    """The key numbers for one state from every dataset, each with its unit, period and its rank among states.
    Good for "tell me about Kerala" or as the start of a comparison."""
    with fixable():
        sid = resolve_state(state)
    facts, tables = [], []
    for key, m in METRICS.items():
        vals = metric_values(key)
        if sid not in vals:
            continue
        v, period = vals[sid]
        rk, n = rank_of(key, sid)
        facts.append({"metric": key, "label": m["label"], "value": v, "unit": m["unit"], "period": period,
                      "rank": f"{rk} of {n} (1 = highest)"})
        tables += m["tables"]
    notes = []
    if sid == "TG":
        notes.append("Telangana has no Census 2011 row: in 2011 it was part of Andhra Pradesh. "
                     "Rice data starts in 2010-11.")
    if sid == "AP":
        notes.append("Census 2011 figures for Andhra Pradesh include present-day Telangana.")
    if sid == "LA":
        notes.append("Ladakh has no Census 2011 row: in 2011 it was part of Jammu and Kashmir.")
    if not any(f["metric"] == "rainfall_mm" for f in facts):
        notes.append("No single rainfall number: this state spans several IMD subdivisions (see the rainfall table).")
    return {"state_id": sid, "state_name": _state_names()[sid], "facts": facts, "notes": notes, "sources": sources(tables)}


UNIT_SLIPS = {1000: "1000 times bigger", 0.001: "1000 times smaller", 100: "100 times bigger",
              0.01: "100 times smaller", 10: "10 times bigger", 0.1: "10 times smaller",
              10 ** 5: "1 lakh times bigger", 10 ** -5: "1 lakh times smaller"}


@mcp.tool(title="Check a fact", annotations=READ_ONLY, structured_output=True)
def check_fact(metric: MetricName, state: str,
               claim: Literal["value", "more_than", "less_than", "highest", "lowest", "top_n"],
               value: float | None = None, other_state: str = "", n: int = 0,
               tolerance_pct: float = 5.0) -> dict[str, Any]:
    """Check one claim about a state against the official number and get a verdict.
    claim="value": `state`'s metric is `value` (in the metric's unit, e.g. thousand tonnes for rice).
    claim="more_than" / "less_than": `state` has more / less than `other_state`.
    claim="highest" / "lowest": `state` is number 1 / last among all states.
    claim="top_n": `state` is in the top `n`.
    Verdicts: TRUE, MOSTLY TRUE (close but not exact), FALSE, CANNOT CHECK (no data). The answer always gives the
    official number, its period and source: if the claim is about another year, say the claim cannot be fully checked."""
    m = METRICS[metric]
    vals = metric_values(metric)
    names = _state_names()
    with fixable():
        sid = resolve_state(state)
        oid = resolve_state(other_state) if claim in ("more_than", "less_than") else ""
    srcs = sources(m["tables"])

    def fact(i: str) -> dict:
        v, period = vals[i]
        rk, total = rank_of(metric, i)
        return {"state": names[i], "value": v, "unit": m["unit"], "period": period, "rank": rk, "out_of": total}

    base = {"metric": metric, "label": m["label"], "claim": claim, "sources": srcs}
    for i in [sid] + ([oid] if oid else []):
        if i not in vals:
            why = f"There is no {m['label'].lower()} figure for {names[i]}. " + metric_notes(metric, [names[i]])
            return {**base, "verdict": "CANNOT CHECK", "official": None, "explanation": why}
    off = fact(sid)
    caveat = f"Official figure is for {off['period']}. If the claim is about a different year, it cannot be fully checked."
    if claim == "value":
        if value is None:
            raise ToolError("claim='value' needs `value` (a number in the metric's unit).")
        o = off["value"]
        diff_pct = abs(value - o) / abs(o) * 100 if o else (0.0 if value == 0 else 100.0)
        tol = max(0.0, float(tolerance_pct))
        verdict = "TRUE" if diff_pct <= tol else "MOSTLY TRUE" if diff_pct <= 3 * tol else "FALSE"
        why = (f"Claimed {value:g} {m['unit']}; official {o:g} {m['unit']} ({off['period']}), "
               f"{diff_pct:.1f}% {'off' if diff_pct else 'exact'}.")
        if verdict == "FALSE" and o:
            for factor, words in UNIT_SLIPS.items():
                if abs(value / o / factor - 1) <= tol / 100:
                    why += f" The claimed number is about {words} than the official one: probably a unit mix-up."
                    break
        return {**base, "verdict": verdict, "official": off, "difference_pct": round(diff_pct, 2),
                "explanation": why, "caveat": caveat}
    if claim in ("more_than", "less_than"):
        other = fact(oid)
        if off["value"] == other["value"]:
            verdict = "FALSE"
        else:
            verdict = "TRUE" if (off["value"] > other["value"]) == (claim == "more_than") else "FALSE"
        word = "more" if claim == "more_than" else "less"
        gap = off["value"] - other["value"]
        why = (f"{off['state']}: {off['value']:g}, {other['state']}: {other['value']:g} {m['unit']} "
               f"({off['period']}). Claim: {off['state']} has {word} -> {verdict}. Gap: {abs(gap):g} {m['unit']}.")
        if off["period"] != other["period"]:
            why += f" Careful: the two figures are from different periods ({off['period']} vs {other['period']})."
        return {**base, "verdict": verdict, "official": off, "other": other, "explanation": why, "caveat": caveat}
    rk, total = off["rank"], off["out_of"]
    if claim == "highest":
        ok = rk == 1
        top_state = max(vals, key=lambda i: vals[i][0])
        why = f"{off['state']} ranks {rk} of {total}."
        if not ok:
            why += f" Highest is {names[top_state]} ({vals[top_state][0]:g})."
    elif claim == "lowest":
        low_state = min(vals, key=lambda i: vals[i][0])
        ok = low_state == sid
        why = f"{off['state']} ranks {rk} of {total} (1 = highest)."
        if not ok:
            why += f" Lowest is {names[low_state]} ({vals[low_state][0]:g})."
    else:
        if n < 1:
            raise ToolError("claim='top_n' needs `n` (for example 5).")
        ok = rk <= n
        why = f"{off['state']} ranks {rk} of {total} (1 = highest), so it is {'' if ok else 'not '}in the top {n}."
    if metric in ("students_per_teacher", "ptr_secondary"):
        why += " Note: for this metric a LOWER number is better (fewer students per teacher)."
    return {**base, "verdict": "TRUE" if ok else "FALSE", "official": off, "explanation": why, "caveat": caveat}


@mcp.tool(title="Search definitions", annotations=READ_ONLY, structured_output=True)
def search_definitions(query: str, k: int = 3) -> dict[str, Any]:
    """Search AID's knowledge base for definitions and caveats: literacy rate, pupil-teacher ratio,
    crop year, IMD subdivisions, Census boundaries, units and more. Cite the source given."""
    return {"query": query, "passages": search_docs(query, max(1, min(int(k), 8)))}


@mcp.tool(title="About this server", annotations=READ_ONLY, structured_output=True)
def about_server() -> dict[str, Any]:
    """Version, what the data covers (periods and sources), limits, and public usage numbers of this server."""
    stats = None
    u = telemetry._usage
    if u is not None:
        stats = u.mcp_stats()
    return {"name": "India Data MCP server", "version": VERSION,
            "website": "https://github.com/elijaharasavilli/Ask-Indias-Data",
            "coverage": {k: {"label": v["label"], "period": ", ".join(sorted({p for _, p in metric_values(k).values()}))}
                         for k, v in METRICS.items()},
            "trend_series": {k: v["label"] for k, v in SERIES.items()},
            "limits": {"max_rows": MAX_ROWS, "query_timeout_seconds": 5, "read_only": True},
            "usage_last_30_days": stats}


# ---------------------------------------------------------------- resources
@mcp.resource("aid://schema", name="schema", title="Database schema and rules", mime_type="text/plain")
def schema_resource() -> str:
    """Every table and column with notes, units and the rules for correct answers."""
    return schema_text(db())


@mcp.resource("aid://sources", name="sources", title="Data sources", mime_type="text/plain")
def sources_resource() -> str:
    """Title, organisation, URL and units of every source table."""
    return "\n".join(f"- {s['table_name']}: {s['title']} ({s['organisation']}). Units: {s['units']}. {s['url']}"
                     for s in sources(list(TABLE_NOTES)))


@mcp.resource("aid://metrics", name="metrics", title="Ready-made metrics and trend series", mime_type="text/plain")
def metrics_resource() -> str:
    """Every metric for compare_states / check_fact and every series for state_trend, with units."""
    lines = ["Metrics (compare_states, state_profile, check_fact):"]
    lines += [f"- {k}: {v['label']} [{v['unit']}]" for k, v in METRICS.items()]
    lines += ["", "Trend series (state_trend):"] + [f"- {k}: {v['label']} [{v['unit']}]" for k, v in SERIES.items()]
    return "\n".join(lines)


# ---------------------------------------------------------------- prompts
@mcp.prompt(title="State report")
def state_report(state: str) -> str:
    """A short, sourced report on one Indian state."""
    return (f"Write a short report on {state} using only the india-data tools. Start with state_profile, then add "
            "one trend with state_trend (for example rice_production or enrolment). For every number give the unit, "
            "the period and the source. Point out anything the data cannot tell. End with 3 interesting comparisons "
            "with other states (use compare_states).")


@mcp.prompt(title="Compare two states")
def compare_two_states(state_a: str, state_b: str, topic: str = "everything") -> str:
    """Side-by-side comparison of two states on a topic (health, education, agriculture...)."""
    return (f"Compare {state_a} and {state_b} on {topic} using only the india-data tools. Use compare_states with "
            "states=[both] for each relevant metric, and state_trend for one change over time. Prefer per-person rates "
            "over totals. Show a small table, say which period each number is from, cite sources, and do not claim "
            "causes from correlations.")


@mcp.prompt(title="Check a claim")
def check_claim(claim: str) -> str:
    """Fact-check a claim about Indian states (a WhatsApp forward, a speech, a headline) against official data."""
    return (f"Fact-check this claim against official data using only the india-data tools:\n\n\"{claim}\"\n\n"
            "1. List each number or comparison in the claim. 2. For each one call check_fact (value, more_than, "
            "less_than, highest, lowest or top_n); for 'grew', 'doubled' or 'fell' claims use state_trend; for anything "
            "else use run_sql. 3. Give a verdict for each part: TRUE, MOSTLY TRUE, FALSE, MISLEADING (right number, "
            "wrong period or unit, or a cherry-picked year) or CANNOT CHECK (the data does not cover it). "
            "4. Show the official number, its period and its source. Be neutral and never guess. "
            "If the claim is in Telugu, Hindi, Tamil or another language, answer in that language.")


@mcp.prompt(title="Trend story")
def trend_story(state: str, topic: str = "rice_production") -> str:
    """Explain how one number changed over the years in a state, and how that compares with others."""
    return (f"Using only the india-data tools, call state_trend with series={topic!r} for {state} and 2 or 3 "
            "comparable states. Explain the change in plain words: first and last value, % change, yearly growth "
            "rate, best and worst year. Mention the period and the source, and any notes the tool gives "
            "(for example Telangana before 2010-11). Do not guess causes.")
