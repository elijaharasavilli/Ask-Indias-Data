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


def bar(title: str, unit: str, rows: list[dict], period: str, srcs: list[dict], note: str = "",
        highlight: list[str] | None = None, switch: dict | None = None, ref: dict | None = None) -> dict:
    """rows: [{state_id, state_name, value, rank?, period?}]"""
    return {"kind": "bar", "title": title, "unit": unit, "period": period, "note": note, "sources": srcs,
            "highlight": highlight or [], "switch": switch, "reference": ref, "map": True,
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


def auto(columns: list[str], rows: list[list], srcs: list[dict], title: str = "",
         names: dict[str, str] | None = None) -> dict:
    """Pick a sensible chart for any query result: a line chart over years, a bar chart per state or name,
    or just a table. Never guesses wildly: when in doubt it shows the table."""
    table = {"kind": "table", "title": title or "Query result", "columns": columns, "rows": rows, "sources": srcs}
    if len(rows) < 2 or len(columns) < 2:
        return table
    lower = [c.lower() for c in columns]

    def numeric(i: int) -> bool:
        vals = [r[i] for r in rows if r[i] is not None]
        return bool(vals) and all(_is_num(v) for v in vals)

    year_i = next((lower.index(c) for c in YEAR_COLS if c in lower and numeric(lower.index(c))), None)
    period_i = next((lower.index(c) for c in PERIOD_COLS if c in lower), None)
    label_i = next((lower.index(c) for c in LABEL_COLS if c in lower), None)
    if label_i is None:
        label_i = next((i for i in range(len(columns)) if i not in (year_i, period_i) and not numeric(i)
                        and lower[i] not in ("state_id",)), None)
    by_code = False
    if label_i is None and "state_id" in lower:
        label_i, by_code = lower.index("state_id"), True
    names = names or {}

    def label(r) -> str:  # state codes are shown as names
        return names.get(r[label_i], str(r[label_i])) if by_code else str(r[label_i])
    skip = {year_i, period_i, label_i} | {i for i, c in enumerate(lower)
                                          if c == "state_id" or re.search(r"(^|_)year$", c)}
    values = [i for i in range(len(columns)) if i not in skip and numeric(i)]
    if not values:
        return table
    v = values[-1]
    unit = columns[v].replace("_", " ")
    nice = unit[:1].upper() + unit[1:]
    if year_i is not None or (period_i is not None and label_i != period_i):
        x_i = period_i if period_i is not None else year_i
        order_i = year_i if year_i is not None else period_i
        groups: dict[str, list] = {}
        for r in sorted(rows, key=lambda r: (str(r[label_i]) if label_i is not None else "", r[order_i])):
            if r[v] is None:
                continue
            name = label(r) if label_i is not None else unit
            groups.setdefault(name, []).append({"x": str(r[x_i]), "y": r[v]})
        clean = all(len({p["x"] for p in pts}) == len(pts) for pts in groups.values())  # one value per year per line
        if clean and 1 <= len(groups) <= 8 and max(len(p) for p in groups.values()) >= 2:
            return {"kind": "line", "title": title or f"{nice} over the years", "unit": unit, "sources": srcs,
                    "series": [{"name": k, "points": p} for k, p in groups.items()], "columns": columns, "rows": rows}
        # one year only (e.g. a ranking for 2024-25): fall through to a bar chart
    if label_i is not None and len(rows) <= 40:
        labels = [label(r) for r in rows]
        if len(set(labels)) == len(labels):
            pts = [{"x": label(r), "y": r[v]} for r in rows if r[v] is not None]
            by = columns[label_i].replace("_", " ")
            return {"kind": "bar", "title": title or f"{nice} by {by}", "unit": unit, "sources": srcs,
                    "series": [{"name": unit, "points": pts}],
                    "map": by_code or lower[label_i] in ("state_name", "state"), "columns": columns, "rows": rows}
    return table
