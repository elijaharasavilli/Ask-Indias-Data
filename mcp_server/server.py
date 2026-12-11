"""India Data MCP server: AID's official Indian datasets as tools for any AI assistant.

Claude, ChatGPT, Cursor, VS Code or any MCP client can call these tools to answer questions
with real government numbers instead of guessing. Everything is read-only and goes
through the same 4 safety layers as AID (app/db.py).

Tools (12). Those marked [chart] show an interactive chart, map or card inside Claude (MCP Apps).
  compare_states      rank or compare states on 23 metrics, with the India figure and per-person versions [chart + map]
  state_trend         change over the years for up to 8 states: growth rate, peak, share of India           [chart]
  check_fact          verdict on a claim: a number, "A more than B", "highest", "top 5"                      [card]
  state_profile       every key number for one state with its rank and the India figure                     [card]
  relate_metrics      how two metrics move together across states (correlation, scatter)                    [chart]
  run_sql             one safe, read-only SELECT; drawn as a chart when the result suits one                [chart]
  make_chart          a chart from any safe query, plus a Vega-Lite spec for other apps                     [chart]
  find_state          any spelling, typo or Indian-script name -> state code
  list_datasets, describe_dataset, search_definitions, about_server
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
from mcp_server import charts, telemetry
from mcp_server.data import (
    METRICS,
    PER_PERSON,
    SERIES,
    TOTAL_OF,
    DataError,
    db,
    metric_notes,
    metric_values,
    rank_of,
    reference,
    relate,
    resolve_state,
    row_counts,
    safe_query,
    series_national,
    series_points,
    series_totals,
    sources,
    states,
    strength,
    tables_in,
    trend_summary,
)
from mcp_server.data import table as as_table

__all__ = ["mcp", "METRICS", "SERIES", "resolve_state", "tables_in", "VERSION", "INSTRUCTIONS"]

VERSION = "1.1.0"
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
Pick the tool by the question. These tools show the user an interactive chart, map or card, so prefer them:
- ranking, top/bottom N, or comparing named states on one number -> compare_states
  (per_person=true for fair comparisons of totals like rice, schools, hospitals)
- change over time, growth, trend, "since 2010", "over the years" -> state_trend
- "is it true that...", a claim, a WhatsApp forward, a headline -> check_fact (one call per number in the claim)
- "tell me about <state>", an overview of one state -> state_profile
- "is X related to Y", "do states with more A have more B" -> relate_metrics
Use run_sql only when none of these fit (it also draws a chart when the result suits one).
Always tell the user the period and the source of each number (every tool returns them). Say whether a figure is
above or below the India figure when the tool gives one. If the data cannot answer, say so. Never invent numbers.
Answer in the user's language. State names may be typed in Hindi, Telugu or Tamil script: the tools understand them.
""" + RULES


@contextmanager
def fixable():
    """Turn data problems into tool errors the AI can read and fix (instead of a crash)."""
    try:
        yield
    except DataError as e:
        raise ToolError(str(e)) from e


@lru_cache(maxsize=1)
def _state_names() -> dict[str, str]:
    return dict(states())


def _switch(metric: str, order: str, top: int | None, fixed: list[str] | None) -> dict:
    partner = PER_PERSON.get(metric) or TOTAL_OF.get(metric)
    return {"current": metric, "metrics": {k: v["label"] for k, v in METRICS.items()}, "order": order, "top": top,
            "fixed_states": fixed, "partner": partner,
            "partner_label": ("Per lakh people" if metric in PER_PERSON else "Totals") if partner else None}


# ---------------------------------------------------------------- tools with a chart, map or card (MCP Apps)
apps = Apps()
apps.add_html_resource(CHART_URI, CHART_HTML, name="chart", title="India Data chart",
                       description="Interactive charts, India tile map, state cards and fact-check cards.",
                       csp=ResourceCsp(), prefers_border=True)


@apps.tool(resource_uri=CHART_URI, name="compare_states", title="Compare and rank states", annotations=READ_ONLY,
           structured_output=True)
def compare_states(metric: MetricName, states: list[str] | None = None, top: int = 0,
                   order: Literal["highest", "lowest"] = "highest", per_person: bool = False) -> dict[str, Any]:
    """Rank or compare Indian states on one number: top N, bottom N, or chosen states side by side. Shows an
    interactive bar chart and an India map, with the India figure (or the median state) as a reference line.
    Use for "which states have the most/least...", "top 10 states by...", "compare Kerala and Bihar on...".
    Give `states` (any spellings, up to 36) or leave it empty and set `top` (default 10). `order`: highest or lowest.
    per_person=true switches a total to its per-person version (fairer between big and small states).
    Metrics: rice_production, rice_kg_per_person, rainfall_mm, schools, schools_per_lakh, enrolment, teachers,
    teachers_per_lakh, students_per_teacher, ptr_secondary, govt_hospitals, govt_hospitals_per_lakh, govt_beds_total,
    govt_beds_per_lakh, measles/bcg/penta_dpt_vaccination_pct, population_lakh_2022, literacy_rate_2011,
    female_literacy_rate_2011, sex_ratio_2011, child_sex_ratio_2011."""
    if per_person and metric in PER_PERSON:
        metric = PER_PERSON[metric]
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
    ref = reference(metric)
    for i, r in enumerate(rows, 1):
        rk, n = rank_of(metric, r["state_id"])
        r["rank"] = i
        r["rank_all_states"] = f"{rk} of {n} (1 = highest)"
        if ref:
            r["vs_" + ("india" if ref["kind"] == "india" else "median")] = (
                "above" if r["value"] > ref["value"] else "below" if r["value"] < ref["value"] else "equal")
    note = metric_notes(metric, missing)
    if metric in TOTAL_OF:
        note = (note + " Per-person figures divide by the NCRB projected population for 2022.").strip()
    period = ", ".join(sorted({r["period"] for r in rows}))
    srcs = sources(m["tables"])
    title = m["label"] + (f": top {len(rows)}" if not chosen and order == "highest" else
                          f": lowest {len(rows)}" if not chosen else "")
    switch = _switch(metric, order, None if chosen else len(rows), [r["state_id"] for r in rows] if chosen else None)
    return {"metric": metric, "label": m["label"], "unit": m["unit"], "rows": rows, "reference": ref, "note": note,
            "sources": srcs, "chart": charts.bar(title, m["unit"], rows, period, srcs, note, switch=switch, ref=ref)}


@apps.tool(resource_uri=CHART_URI, name="state_trend", title="Trend over the years", annotations=READ_ONLY,
           structured_output=True)
def state_trend(series: SeriesName, states: list[str], from_year: int = 0, to_year: int = 0) -> dict[str, Any]:
    """Trend, growth or change over time for 1 to 8 Indian states, shown as an interactive line chart. Use for
    "how did X change", "since 2010", "over the years", "growth of", "trend in". Returns every year plus first, last,
    change, % change, yearly growth rate (CAGR), peak and lowest year, and each state's share of the all-state total.
    Series: rice_production (crop years 2004-05 to 2024-25), rainfall_mm (2000-2024, only states covered by one IMD
    subdivision), schools, enrolment, teachers, students_per_teacher (with an India line), ptr_secondary (academic
    years 2021-22 to 2025-26). Optional from_year / to_year: first year of the crop/academic year (e.g. 2010)."""
    s = SERIES[series]
    if not states:
        raise ToolError("Give 1 to 8 states, e.g. [\"Punjab\", \"Andhra Pradesh\"]. Use compare_states for a ranking.")
    with fixable():
        ids = list(dict.fromkeys(resolve_state(x) for x in states))[:8]
    fy, ty = int(from_year or 0), int(to_year or 0)
    pts = series_points(series, ids, fy, ty)
    names = _state_names()
    totals = series_totals(series)
    out, missing, notes = [], [], []
    for sid in ids:
        if not pts[sid]:
            missing.append(names[sid])
            continue
        summary = trend_summary(pts[sid])
        last = pts[sid][-1]
        if totals.get(last["year"]):
            summary["share_of_all_states_pct"] = round(100 * last["value"] / totals[last["year"]], 1)
        out.append({"state_id": sid, "state_name": names[sid], "points": pts[sid], "summary": summary})
    if missing:
        notes.append(f"No data for: {', '.join(missing)} in this range.")
        if series == "rainfall_mm":
            notes.append("Rainfall is published per IMD subdivision; states spread over several subdivisions are not in "
                         "this series. Use run_sql on the rainfall table for their subdivisions.")
    if series == "rice_production" and "TG" in ids:
        notes.append("Telangana's rice numbers start in 2010-11 (before that it was part of Andhra Pradesh), so "
                     "Andhra Pradesh's earlier numbers include Telangana.")
    if series in ("schools", "enrolment", "teachers", "students_per_teacher", "ptr_secondary"):
        notes.append("UDISE+ academic years; 2021-22 onward uses the same method, so years compare fairly.")
    india = [p for p in series_national(series) if (not fy or p["year"] >= fy) and (not ty or p["year"] <= ty)]
    srcs = sources(s["tables"])
    yrs = [p["period"] for o in out for p in o["points"]]
    period = f"{min(yrs)} to {max(yrs)}" if yrs else ""
    lines = [{"name": o["state_name"], "points": [{"x": p["period"], "y": p["value"]} for p in o["points"]]} for o in out]
    if india and out:
        lines.append({"name": "India", "reference": True, "points": [{"x": p["period"], "y": p["value"]} for p in india]})
    chart = {"kind": "line", "title": s["label"], "unit": s["unit"], "period": period, "note": " ".join(notes),
             "sources": srcs, "series": lines}
    return {"series": series, "label": s["label"], "unit": s["unit"], "period": period, "states": out,
            "india": india or None, "note": " ".join(notes), "sources": srcs, "chart": chart}


# Where "above India" is clearly good news (green) or bad news (red). Everything else (rainfall, population, totals)
# is shown in grey: being above or below the median is not good or bad by itself.
HIGHER_IS_BETTER = {"literacy_rate_2011", "female_literacy_rate_2011", "measles_vaccination_pct", "bcg_vaccination_pct",
                    "penta_dpt_vaccination_pct", "govt_beds_per_lakh", "govt_hospitals_per_lakh", "schools_per_lakh",
                    "teachers_per_lakh"}

UNIT_SLIPS = {1000: "1000 times bigger", 0.001: "1000 times smaller", 100: "100 times bigger",
              0.01: "100 times smaller", 10: "10 times bigger", 0.1: "10 times smaller",
              10 ** 5: "1 lakh times bigger", 10 ** -5: "1 lakh times smaller"}


def _claim_text(m: dict, claim: str, state: str, value, other: str, n: int) -> str:
    label = m["label"].split(" (")[0].lower()
    return {"value": f"{state}: {label} is {value:g} {m['unit']}" if value is not None else "",
            "more_than": f"{state} has more {label} than {other}",
            "less_than": f"{state} has less {label} than {other}",
            "highest": f"{state} has the highest {label}",
            "lowest": f"{state} has the lowest {label}",
            "top_n": f"{state} is in the top {n} for {label}"}[claim]


@apps.tool(resource_uri=CHART_URI, name="check_fact", title="Fact-check a claim", annotations=READ_ONLY,
           structured_output=True)
def check_fact(metric: MetricName, state: str,
               claim: Literal["value", "more_than", "less_than", "highest", "lowest", "top_n"],
               value: float | None = None, other_state: str = "", n: int = 0,
               tolerance_pct: float = 5.0) -> dict[str, Any]:
    """Fact-check one claim about an Indian state against the official number and get a verdict card
    (TRUE / MOSTLY TRUE / FALSE / CANNOT CHECK). Use for "is it true that...", WhatsApp forwards, headlines, speeches.
    claim="value": `state`'s metric is `value` (in the metric's unit, e.g. thousand tonnes for rice).
    claim="more_than" / "less_than": `state` has more / less than `other_state`.
    claim="highest" / "lowest": `state` is number 1 / last among all states. claim="top_n": in the top `n`.
    The answer always gives the official number, its period and source; if the claim is about another year,
    say it cannot be fully checked. For claims about change over time use state_trend."""
    m = METRICS[metric]
    vals = metric_values(metric)
    names = _state_names()
    with fixable():
        sid = resolve_state(state)
        oid = resolve_state(other_state) if claim in ("more_than", "less_than") else ""
    if claim == "value" and value is None:
        raise ToolError("claim='value' needs `value` (a number in the metric's unit).")
    if claim == "top_n" and n < 1:
        raise ToolError("claim='top_n' needs `n` (for example 5).")
    srcs = sources(m["tables"])
    claim_text = _claim_text(m, claim, names[sid], value, names.get(oid, ""), n)

    def fact(i: str) -> dict:
        v, period = vals[i]
        rk, total = rank_of(metric, i)
        return {"state": names[i], "state_id": i, "value": v, "unit": m["unit"], "period": period, "rank": rk,
                "out_of": total}

    def done(verdict: str, why: str, off: dict | None, other: dict | None = None, bars: list | None = None,
             caveat: str = "", **extra) -> dict:
        card = {"kind": "factcheck", "title": "Fact check", "verdict": verdict, "claim": claim_text, "explanation": why,
                "caveat": caveat, "unit": m["unit"], "label": m["label"], "sources": srcs, "bars": bars or [],
                "highlight": [names[sid]]}
        out = {"metric": metric, "label": m["label"], "claim": claim, "claim_text": claim_text, "verdict": verdict,
               "official": off, "explanation": why, "sources": srcs, "chart": card, **extra}
        if other:
            out["other"] = other
        if caveat:
            out["caveat"] = caveat
        return out

    for i in [sid] + ([oid] if oid else []):
        if i not in vals:
            return done("CANNOT CHECK", f"There is no {m['label'].lower()} figure for {names[i]}. "
                        + metric_notes(metric, [names[i]]), None)
    off = fact(sid)
    caveat = f"Official figure is for {off['period']}. If the claim is about a different year, it cannot be fully checked."
    if claim == "value":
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
        bars = [{"x": "Claimed", "y": value}, {"x": f"Official ({off['period']})", "y": o}]
        return done(verdict, why, off, bars=bars, caveat=caveat, difference_pct=round(diff_pct, 2))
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
        bars = [{"x": off["state"], "y": off["value"]}, {"x": other["state"], "y": other["value"]}]
        return done(verdict, why, off, other, bars=bars, caveat=caveat)
    rk, total = off["rank"], off["out_of"]
    ranked = sorted(vals, key=lambda i: vals[i][0], reverse=(claim != "lowest"))
    if claim == "highest":
        ok = rk == 1
        why = f"{off['state']} ranks {rk} of {total}."
        if not ok:
            why += f" Highest is {names[ranked[0]]} ({vals[ranked[0]][0]:g})."
    elif claim == "lowest":
        ok = ranked[0] == sid
        why = f"{off['state']} ranks {rk} of {total} (1 = highest)."
        if not ok:
            why += f" Lowest is {names[ranked[0]]} ({vals[ranked[0]][0]:g})."
    else:
        ok = rk <= n
        why = f"{off['state']} ranks {rk} of {total} (1 = highest), so it is {'' if ok else 'not '}in the top {n}."
    if metric in ("students_per_teacher", "ptr_secondary"):
        why += " Note: for this metric a LOWER number is better (fewer students per teacher)."
    show = ranked[: max(5, n if claim == "top_n" else 5)]
    if sid not in show:
        show.append(sid)
    bars = [{"x": names[i], "y": vals[i][0]} for i in show]
    return done("TRUE" if ok else "FALSE", why, off, bars=bars, caveat=caveat)


@apps.tool(resource_uri=CHART_URI, name="state_profile", title="State profile", annotations=READ_ONLY,
           structured_output=True)
def state_profile(state: str) -> dict[str, Any]:
    """Overview of one Indian state ("tell me about Kerala", "Telangana facts"): every key number with its unit,
    period, rank among states and the India figure (or median state), shown as a profile card."""
    with fixable():
        sid = resolve_state(state)
    facts, tables = [], []
    for key, m in METRICS.items():
        vals = metric_values(key)
        if sid not in vals:
            continue
        v, period = vals[sid]
        rk, n = rank_of(key, sid)
        ref = reference(key)
        f = {"metric": key, "label": m["label"], "value": v, "unit": m["unit"], "period": period,
             "rank": f"{rk} of {n} (1 = highest)", "rank_number": rk, "out_of": n}
        if ref:
            f["reference"] = ref
            f["vs_reference"] = "above" if v > ref["value"] else "below" if v < ref["value"] else "equal"
        facts.append(f)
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
    name = _state_names()[sid]
    srcs = sources(tables)
    card = {"kind": "profile", "title": name, "state_id": sid, "facts": facts, "note": " ".join(notes), "sources": srcs,
            "lower_is_better": [k for k, v in METRICS.items() if v.get("lower_is_better")],
            "higher_is_better": sorted(HIGHER_IS_BETTER)}
    return {"state_id": sid, "state_name": name, "facts": facts, "notes": notes, "sources": srcs, "chart": card}


@apps.tool(resource_uri=CHART_URI, name="relate_metrics", title="How two metrics relate", annotations=READ_ONLY,
           structured_output=True)
def relate_metrics(metric_x: MetricName, metric_y: MetricName) -> dict[str, Any]:
    """Do two numbers move together across Indian states? ("is literacy related to hospital beds", "do states with
    more teachers have better ...") Returns the correlation (Pearson r and rank-based Spearman rho), how strong it
    is in words, the states furthest from the trend, and an interactive scatter chart. Correlation is not causation:
    say so, and mention when the two metrics come from different years."""
    if metric_x == metric_y:
        raise ToolError("Pick two different metrics.")
    mx, my = METRICS[metric_x], METRICS[metric_y]
    r = relate(metric_x, metric_y)
    names = _state_names()
    n = len(r["ids"])
    if n < 5:
        raise ToolError(f"Only {n} states have both numbers: too few to say anything. Try other metrics.")
    outliers = []
    if r["fit"]:
        f = r["fit"]
        res = [(abs(y - (f["slope"] * x + f["intercept"])), i) for i, x, y in zip(r["ids"], r["xs"], r["ys"], strict=True)]
        outliers = [names[i] for _, i in sorted(res, reverse=True)[:3]]
    px, py = ", ".join(r["periods"][0]), ", ".join(r["periods"][1])
    word = strength(r["pearson_r"])
    notes = ["Correlation is not causation: other things (size, income, geography) can drive both."]
    if px != py:
        notes.append(f"The two numbers are from different periods ({px} vs {py}).")
    if metric_x.endswith("_2011") or metric_y.endswith("_2011"):
        notes.append("Census 2011 uses 2011 boundaries: Telangana and Ladakh are not included.")
    srcs = sources(mx["tables"] + my["tables"])
    points = [{"x": x, "y": y, "label": names[i]} for i, x, y in zip(r["ids"], r["xs"], r["ys"], strict=True)]
    chart = {"kind": "scatter", "title": f"{mx['label'].split(' (')[0]} vs {my['label'].split(' (')[0]}",
             "x_label": f"{mx['label'].split(' (')[0]} ({mx['unit']}, {px})",
             "y_label": f"{my['label'].split(' (')[0]} ({my['unit']}, {py})", "points": points, "fit": r["fit"],
             "stat": f"r = {r['pearson_r']} ({word}), n = {n} states", "note": " ".join(notes), "sources": srcs}
    return {"metric_x": metric_x, "metric_y": metric_y, "states": n, "pearson_r": r["pearson_r"],
            "spearman_rho": r["spearman_rho"], "strength": word, "furthest_from_trend": outliers,
            "periods": {"x": px, "y": py}, "notes": notes, "sources": srcs, "chart": chart}


@apps.tool(resource_uri=CHART_URI, name="run_sql", title="Run a safe SQL query", annotations=READ_ONLY,
           structured_output=True)
def run_sql(sql: str) -> dict[str, Any]:
    """Run ONE read-only SELECT (DuckDB SQL) on the India Data database: for questions the other tools don't cover.
    For rankings use compare_states, for change over years state_trend, for claims check_fact (they show richer
    charts). The result is drawn as a chart when it suits one (years -> line, one row per state -> bar).
    At most 200 rows; queries over 5 seconds are stopped. Join on state_id and take names from the states table.
    Check units and periods in describe_dataset."""
    with fixable():
        res = safe_query(sql, MAX_ROWS)
    srcs = sources(tables_in(res.sql))
    return {**as_table(res), "sql": res.sql, "sources": srcs, "chart": charts.auto(res.columns, res.rows, srcs,
                                                                                names=_state_names())}


@apps.tool(resource_uri=CHART_URI, name="make_chart", title="Make a chart", annotations=READ_ONLY, structured_output=True)
def make_chart(sql: str, x: str, y: str, kind: Literal["bar", "line", "point"] = "bar", title: str = "",
               series_column: str = "") -> dict[str, Any]:
    """Draw any safe SELECT as a chart: interactive in Claude, plus a Vega-Lite spec for other apps.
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
        chart = {"kind": "bar", "title": title, "unit": y, "sources": srcs, "series": [{"name": y, "points": pts}],
                 "map": x in ("state_name", "state")}
    spec = charts.vega_lite(rows, x, y, kind, title)
    if series_column:
        spec["encoding"]["color"] = {"field": series_column, "type": "nominal"}
    return {"vega_lite": spec, **as_table(res), "sql": res.sql, "sources": srcs, "chart": chart}


# ---------------------------------------------------------------- the server
mcp = MCPServer(
    name="india-data",
    title="India Data (AID)",
    description="Official Indian government statistics (RBI, UDISE+, NFHS-5, Census 2011, NCRB, IMD) as safe, "
                "read-only tools, with interactive charts, an India map, state cards and fact-checking.",
    instructions=INSTRUCTIONS,
    website_url="https://github.com/elijaharasavilli/Ask-Indias-Data",
    icons=[ICON],
    version=VERSION,
    extensions=[apps],
    middleware=[telemetry.middleware],
)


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
    """Every metric for compare_states / check_fact / relate_metrics and every series for state_trend, with units."""
    lines = ["Metrics (compare_states, state_profile, check_fact, relate_metrics):"]
    for k, v in METRICS.items():
        ref = reference(k)
        extra = f" (per-person version: {PER_PERSON[k]})" if k in PER_PERSON else ""
        refs = f"; {ref['label']}: {ref['value']:g}" if ref else ""
        lines.append(f"- {k}: {v['label']} [{v['unit']}{refs}]{extra}")
    lines += ["", "Trend series (state_trend):"] + [f"- {k}: {v['label']} [{v['unit']}]" for k, v in SERIES.items()]
    return "\n".join(lines)


# ---------------------------------------------------------------- prompts
@mcp.prompt(title="State report")
def state_report(state: str) -> str:
    """A short, sourced report on one Indian state."""
    return (f"Write a short report on {state} using only the india-data tools. Start with state_profile, then add "
            "one trend with state_trend (for example rice_production or enrolment). For every number give the unit, "
            "the period and the source, and say whether it is above or below the India figure. Point out anything the "
            "data cannot tell. End with 3 interesting comparisons with other states (use compare_states).")


@mcp.prompt(title="Compare two states")
def compare_two_states(state_a: str, state_b: str, topic: str = "everything") -> str:
    """Side-by-side comparison of two states on a topic (health, education, agriculture...)."""
    return (f"Compare {state_a} and {state_b} on {topic} using only the india-data tools. Use compare_states with "
            "states=[both] (per_person=true for totals) for each relevant metric, and state_trend for one change over "
            "time. Show a small table, say which period each number is from, cite sources, and do not claim causes "
            "from correlations.")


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
            "rate, best and worst year, share of all states. Mention the period and the source, and any notes the tool "
            "gives (for example Telangana before 2010-11). Do not guess causes.")
