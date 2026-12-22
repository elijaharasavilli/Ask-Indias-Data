"""Chart payloads for the chart app (ui/chart.html). Every tool result that can be drawn carries a "chart".

kinds: bar (rankings, with an optional India/median line, a map view and a per-person toggle), line (trends),
scatter (how two metrics relate), profile (one state's card), factcheck (verdict card), table (anything else).
Clients without MCP Apps simply ignore the "chart" key and read the numbers.
"""
from __future__ import annotations

import re
from typing import Any

YEAR_COLS = ("start_year", "year", "as_of_year")
PERIOD_COLS = ("crop_year", "academic_year", "survey")
LABEL_COLS = ("state_name", "state", "subdivision", "name")


BAR_OPTIONS = {"note", "highlight", "switch", "ref"}


def bar(title: str, unit: str, rows: list[dict], period: str, srcs: list[dict], **opts: Any) -> dict:
    """rows: [{state_id, state_name, value, rank?, period?}]
    opts: note (text under the chart), highlight (state ids), switch (the per-person toggle), ref (reference line)."""
    unknown = set(opts) - BAR_OPTIONS
    if unknown:
        raise TypeError(f"bar() got unknown options: {', '.join(sorted(unknown))}")
    return {"kind": "bar", "title": title, "unit": unit, "period": period, "note": opts.get("note", ""), "sources": srcs,
            "highlight": opts.get("highlight") or [], "switch": opts.get("switch"), "reference": opts.get("ref"),
            "map": True,
            "series": [{"name": unit, "points": [{"x": r["state_name"], "id": r.get("state_id"), "y": r["value"],
                                                   "rank": r.get("rank"), "period": r.get("period")} for r in rows]}]}


def vega_lite(rows: list[dict], x: str, y: str, kind: str, title: str) -> dict:
    enc: dict[str, Any] = {"x": {"field": x, "type": "quantitative" if kind == "point" else "ordinal",
                                 "sort": None if kind == "line" else "-y"},
                           "y": {"field": y, "type": "quantitative"},
                           "tooltip": [{"field": c} for c in (rows[0].keys() if rows else [x, y])]}
    return {"$schema": "https://vega.github.io/schema/vega-lite/v5.json", "title": title,
            "mark": {"type": kind, "tooltip": True}, "encoding": enc, "data": {"values": rows}}


def _is_num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _numeric(rows: list[list], i: int) -> bool:
    vals = [r[i] for r in rows if r[i] is not None]
    return bool(vals) and all(_is_num(v) for v in vals)


def _roles(columns: list[str], rows: list[list]) -> dict[str, Any]:
    """Which column is the year, the period text, the label (state or name) and the value."""
    lower = [c.lower() for c in columns]
    year_i = next((lower.index(c) for c in YEAR_COLS if c in lower and _numeric(rows, lower.index(c))), None)
    period_i = next((lower.index(c) for c in PERIOD_COLS if c in lower), None)
    label_i = next((lower.index(c) for c in LABEL_COLS if c in lower), None)
    if label_i is None:
        label_i = next((i for i in range(len(columns)) if i not in (year_i, period_i) and not _numeric(rows, i)
                        and lower[i] != "state_id"), None)
    by_code = label_i is None and "state_id" in lower
    if by_code:
        label_i = lower.index("state_id")
    skip = {year_i, period_i, label_i} | {i for i, c in enumerate(lower) if c == "state_id" or re.search(r"(^|_)year$", c)}
    values = [i for i in range(len(columns)) if i not in skip and _numeric(rows, i)]
    return {"lower": lower, "year": year_i, "period": period_i, "label": label_i, "by_code": by_code,
            "value": values[-1] if values else None}


def _line(columns, rows, srcs, title, c: dict, label) -> dict | None:
    """One line per state (or one line), if every line has one value per year and there are 1-8 lines."""
    v, label_i = c["value"], c["label"]
    unit = columns[v].replace("_", " ")
    x_i = c["period"] if c["period"] is not None else c["year"]
    order_i = c["year"] if c["year"] is not None else c["period"]
    groups: dict[str, list] = {}
    for r in sorted(rows, key=lambda r: (str(r[label_i]) if label_i is not None else "", r[order_i])):
        if r[v] is not None:
            groups.setdefault(label(r) if label_i is not None else unit, []).append({"x": str(r[x_i]), "y": r[v]})
    clean = all(len({p["x"] for p in pts}) == len(pts) for pts in groups.values())  # one value per year per line
    if not (clean and 1 <= len(groups) <= 8 and max(len(p) for p in groups.values()) >= 2):
        return None  # one year only (e.g. a ranking for 2024-25): a bar chart fits better
    return {"kind": "line", "title": title or f"{unit[:1].upper() + unit[1:]} over the years", "unit": unit,
            "sources": srcs, "series": [{"name": k, "points": p} for k, p in groups.items()],
            "columns": columns, "rows": rows}


def _bar(columns, rows, srcs, title, c: dict, label) -> dict | None:
    """One bar per state or name, if there are at most 40 and no name repeats."""
    v, label_i = c["value"], c["label"]
    if label_i is None or len(rows) > 40:
        return None
    labels = [label(r) for r in rows]
    if len(set(labels)) != len(labels):
        return None
    unit = columns[v].replace("_", " ")
    by = columns[label_i].replace("_", " ")
    return {"kind": "bar", "title": title or f"{unit[:1].upper() + unit[1:]} by {by}", "unit": unit, "sources": srcs,
            "series": [{"name": unit, "points": [{"x": label(r), "y": r[v]} for r in rows if r[v] is not None]}],
            "map": c["by_code"] or c["lower"][label_i] in ("state_name", "state"), "columns": columns, "rows": rows}


def auto(columns: list[str], rows: list[list], srcs: list[dict], title: str = "",
         names: dict[str, str] | None = None) -> dict:
    """Pick a sensible chart for any query result: a line chart over years, a bar chart per state or name,
    or just a table. Never guesses wildly: when in doubt it shows the table."""
    table = {"kind": "table", "title": title or "Query result", "columns": columns, "rows": rows, "sources": srcs}
    if len(rows) < 2 or len(columns) < 2:
        return table
    c = _roles(columns, rows)
    if c["value"] is None:
        return table
    names = names or {}

    def label(r) -> str:  # state codes are shown as names
        return names.get(r[c["label"]], str(r[c["label"]])) if c["by_code"] else str(r[c["label"]])

    chart = None
    if c["year"] is not None or (c["period"] is not None and c["label"] != c["period"]):
        chart = _line(columns, rows, srcs, title, c, label)
    return chart or _bar(columns, rows, srcs, title, c, label) or table
