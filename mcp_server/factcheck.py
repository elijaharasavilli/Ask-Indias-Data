"""Fact-checking one claim about a state against the official number: the verdicts behind the check_fact tool."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from mcp_server.data import METRICS, metric_notes, rank_of, sources

UNIT_SLIPS = {1000: "1000 times bigger", 0.001: "1000 times smaller", 100: "100 times bigger",
              0.01: "100 times smaller", 10: "10 times bigger", 0.1: "10 times smaller",
              10 ** 5: "1 lakh times bigger", 10 ** -5: "1 lakh times smaller"}
LOWER_IS_BETTER = ("students_per_teacher", "ptr_secondary")


@dataclass
class Claim:
    metric: str
    kind: str  # value, more_than, less_than, highest, lowest, top_n
    sid: str  # the state the claim is about
    oid: str = ""  # the other state (more_than / less_than)
    value: float | None = None  # the claimed number (kind="value")
    n: int = 0  # top_n
    tolerance_pct: float = 5.0


def claim_text(m: dict, claim: str, state: str, value, other: str, n: int) -> str:
    label = m["label"].split(" (")[0].lower()
    return {"value": f"{state}: {label} is {value:g} {m['unit']}" if value is not None else "",
            "more_than": f"{state} has more {label} than {other}",
            "less_than": f"{state} has less {label} than {other}",
            "highest": f"{state} has the highest {label}",
            "lowest": f"{state} has the lowest {label}",
            "top_n": f"{state} is in the top {n} for {label}"}[claim]


class _Check:
    """One claim being checked: the official figures, and how the result card is built."""

    def __init__(self, c: Claim, vals: dict, names: dict[str, str]):
        self.c, self.vals, self.names = c, vals, names
        self.m = METRICS[c.metric]
        self.srcs = sources(self.m["tables"])
        self.text = claim_text(self.m, c.kind, names[c.sid], c.value, names.get(c.oid, ""), c.n)

    def fact(self, i: str) -> dict:
        v, period = self.vals[i]
        rk, total = rank_of(self.c.metric, i)
        return {"state": self.names[i], "state_id": i, "value": v, "unit": self.m["unit"], "period": period,
                "rank": rk, "out_of": total}

    def result(self, verdict: str, why: str, off: dict | None, other: dict | None = None, bars: list | None = None,
               caveat: str = "", **extra) -> dict:
        m = self.m
        card = {"kind": "factcheck", "title": "Fact check", "verdict": verdict, "claim": self.text, "explanation": why,
                "caveat": caveat, "unit": m["unit"], "label": m["label"], "sources": self.srcs, "bars": bars or [],
                "highlight": [self.names[self.c.sid]]}
        out = {"metric": self.c.metric, "label": m["label"], "claim": self.c.kind, "claim_text": self.text,
               "verdict": verdict, "official": off, "explanation": why, "sources": self.srcs, "chart": card, **extra}
        if other:
            out["other"] = other
        if caveat:
            out["caveat"] = caveat
        return out


def _unit_slip(value: float, official: float, tol: float) -> str:
    """Why a claimed number is far off, when it is a unit mix-up (for example 1000 times bigger)."""
    for factor, words in UNIT_SLIPS.items():
        if abs(value / official / factor - 1) <= tol / 100:
            return f" The claimed number is about {words} than the official one: probably a unit mix-up."
    return ""


def _judge_value(k: _Check, off: dict, caveat: str) -> dict:
    value, o, unit = k.c.value, off["value"], k.m["unit"]
    diff_pct = abs(value - o) / abs(o) * 100 if o else (0.0 if value == 0 else 100.0)
    tol = max(0.0, float(k.c.tolerance_pct))
    verdict = "TRUE" if diff_pct <= tol else "MOSTLY TRUE" if diff_pct <= 3 * tol else "FALSE"
    why = (f"Claimed {value:g} {unit}; official {o:g} {unit} ({off['period']}), "
           f"{diff_pct:.1f}% {'off' if diff_pct else 'exact'}.")
    if verdict == "FALSE" and o:
        why += _unit_slip(value, o, tol)
    bars = [{"x": "Claimed", "y": value}, {"x": f"Official ({off['period']})", "y": o}]
    return k.result(verdict, why, off, bars=bars, caveat=caveat, difference_pct=round(diff_pct, 2))


def _judge_compare(k: _Check, off: dict, caveat: str) -> dict:
    other = k.fact(k.c.oid)
    more = k.c.kind == "more_than"
    if off["value"] == other["value"]:
        verdict = "FALSE"
    else:
        verdict = "TRUE" if (off["value"] > other["value"]) == more else "FALSE"
    unit = k.m["unit"]
    gap = off["value"] - other["value"]
    why = (f"{off['state']}: {off['value']:g}, {other['state']}: {other['value']:g} {unit} "
           f"({off['period']}). Claim: {off['state']} has {'more' if more else 'less'} -> {verdict}. "
           f"Gap: {abs(gap):g} {unit}.")
    if off["period"] != other["period"]:
        why += f" Careful: the two figures are from different periods ({off['period']} vs {other['period']})."
    bars = [{"x": off["state"], "y": off["value"]}, {"x": other["state"], "y": other["value"]}]
    return k.result(verdict, why, off, other, bars=bars, caveat=caveat)


def _judge_rank(k: _Check, off: dict, caveat: str) -> dict:
    c, vals, names = k.c, k.vals, k.names
    rk, total = off["rank"], off["out_of"]
    ranked = sorted(vals, key=lambda i: vals[i][0], reverse=(c.kind != "lowest"))
    if c.kind == "highest":
        ok = rk == 1
        why = f"{off['state']} ranks {rk} of {total}." + ("" if ok else
                                                           f" Highest is {names[ranked[0]]} ({vals[ranked[0]][0]:g}).")
    elif c.kind == "lowest":
        ok = ranked[0] == c.sid
        why = f"{off['state']} ranks {rk} of {total} (1 = highest)." + ("" if ok else
                                                                        f" Lowest is {names[ranked[0]]} ({vals[ranked[0]][0]:g}).")
    else:
        ok = rk <= c.n
        why = f"{off['state']} ranks {rk} of {total} (1 = highest), so it is {'' if ok else 'not '}in the top {c.n}."
    if c.metric in LOWER_IS_BETTER:
        why += " Note: for this metric a LOWER number is better (fewer students per teacher)."
    show = ranked[: max(5, c.n if c.kind == "top_n" else 5)]
    if c.sid not in show:
        show.append(c.sid)
    bars = [{"x": names[i], "y": vals[i][0]} for i in show]
    return k.result("TRUE" if ok else "FALSE", why, off, bars=bars, caveat=caveat)


def check(c: Claim, vals: dict, names: dict[str, str]) -> dict[str, Any]:
    """The verdict card for one claim. vals: {state_id: (value, period)}; names: {state_id: name}."""
    k = _Check(c, vals, names)
    for i in [c.sid] + ([c.oid] if c.oid else []):
        if i not in vals:
            return k.result("CANNOT CHECK", f"There is no {k.m['label'].lower()} figure for {names[i]}. "
                            + metric_notes(c.metric, [names[i]]), None)
    off = k.fact(c.sid)
    caveat = f"Official figure is for {off['period']}. If the claim is about a different year, it cannot be fully checked."
    if c.kind == "value":
        return _judge_value(k, off, caveat)
    if c.kind in ("more_than", "less_than"):
        return _judge_compare(k, off, caveat)
    return _judge_rank(k, off, caveat)
