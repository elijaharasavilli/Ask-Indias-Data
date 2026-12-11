"""India Data MCP server 1.1: charts more often, India map, state card, fact-check card, India reference line,
per-person metrics and toggle, and the relation tool. Values are always checked against the database itself."""
import re
from pathlib import Path

import anyio
import pytest
from mcp import Client

from app.db import SafeDB
from mcp_server import charts
from mcp_server.data import METRICS, PER_PERSON, metric_values, pearson, reference, states, strength
from mcp_server.server import INSTRUCTIONS, mcp

db = SafeDB()
HTML = (Path(__file__).resolve().parent.parent / "mcp_server" / "ui" / "chart.html").read_text(encoding="utf-8")


def call(name: str, args: dict | None = None):
    async def go():
        async with Client(mcp) as c:
            return await c.call_tool(name, args or {})
    return anyio.run(go)


def ok(name: str, args: dict | None = None) -> dict:
    r = call(name, args)
    assert not r.is_error, r.content
    return r.structured_content


def err(name: str, args: dict) -> str:
    r = call(name, args)
    assert r.is_error
    return " ".join(getattr(c, "text", "") for c in r.content)


def tools() -> dict:
    async def go():
        async with Client(mcp) as c:
            return {t.name: t for t in (await c.list_tools()).tools}
    return anyio.run(go)


# ---- 1. charts appear more often --------------------------------------------------------------
def test_descriptions_lead_with_what_people_ask():
    t = tools()
    assert t["compare_states"].description.startswith("Rank or compare Indian states")
    assert t["state_trend"].description.startswith("Trend, growth or change over time")
    assert t["check_fact"].description.startswith("Fact-check")
    assert "For rankings use compare_states, for change over years state_trend" in t["run_sql"].description
    for word in ("over time", "state_trend", "compare_states", "check_fact", "relate_metrics", "run_sql only when"):
        assert word in INSTRUCTIONS


def test_run_sql_draws_the_question_that_used_to_be_text():
    # The query Claude wrote for "How did rice production change in Punjab and Telangana since 2010?"
    out = ok("run_sql", {"sql": "SELECT s.state_name, r.crop_year, r.production_thousand_tonnes FROM rice_production r "
                                "JOIN states s USING (state_id) WHERE state_id IN ('PB','TG') AND start_year >= 2010 "
                                "ORDER BY r.start_year"})
    ch = out["chart"]
    assert ch["kind"] == "line" and {s["name"] for s in ch["series"]} == {"Punjab", "Telangana"}
    assert all(len(s["points"]) == 15 for s in ch["series"]) and ch["title"].endswith("over the years")


@pytest.mark.parametrize("sql,kind", [
    ("SELECT start_year, production_thousand_tonnes FROM rice_production WHERE state_id='PB' ORDER BY 1", "line"),
    ("SELECT s.state_name, e.teachers FROM education e JOIN states s USING (state_id) WHERE start_year=2025 "
     "ORDER BY 2 DESC LIMIT 8", "bar"),
    ("SELECT crop_year, production_thousand_tonnes, state_id FROM rice_production WHERE crop_year='2024-25' "
     "ORDER BY 2 DESC LIMIT 5", "bar"),
    ("SELECT subdivision, rainfall_mm FROM rainfall WHERE year=2024 ORDER BY 2 DESC LIMIT 6", "bar"),
    ("SELECT sum(schools) FROM education WHERE start_year=2025", "table"),
    ("SELECT state_id, state_name FROM states", "table"),
])
def test_run_sql_picks_a_sensible_chart(sql, kind):
    assert ok("run_sql", {"sql": sql})["chart"]["kind"] == kind


def test_auto_chart_uses_state_names_and_never_mixes_lines():
    out = ok("run_sql", {"sql": "SELECT state_id, crop_year, production_thousand_tonnes FROM rice_production "
                                "WHERE state_id IN ('PB','TG') AND crop_year IN ('2010-11','2024-25')"})
    assert sorted((s["name"], len(s["points"])) for s in out["chart"]["series"]) == [("Punjab", 2), ("Telangana", 2)]
    bar = ok("run_sql", {"sql": "SELECT state_id, production_thousand_tonnes FROM rice_production "
                                "WHERE crop_year='2024-25' ORDER BY 2 DESC LIMIT 3"})["chart"]
    assert bar["series"][0]["points"][0]["x"] == "Uttar Pradesh" and bar["map"] is True
    # two values for the same year in one line would be wrong: show the table instead
    mixed = charts.auto(["year", "v"], [[2020, 1], [2020, 2], [2021, 3]], [])
    assert mixed["kind"] == "table"


# ---- 2. India map ------------------------------------------------------------------------------
def test_map_has_every_state_and_bars_carry_codes():
    tiles = re.findall(r'\["([A-Z]{2})",\d,\d\]', HTML)
    assert sorted(tiles) == sorted(states())
    pts = ok("compare_states", {"metric": "schools", "top": 5})["chart"]["series"][0]["points"]
    assert all(p["id"] in states() for p in pts)
    for fn in ("function drawMap", "function renderProfile", "function renderFact", "function drawScatter"):
        assert fn in HTML


# ---- 3. state profile card ---------------------------------------------------------------------
def test_state_profile_card():
    out = ok("state_profile", {"state": "తెలంగాణ"})
    card = out["chart"]
    assert card["kind"] == "profile" and card["title"] == "Telangana"
    beds = next(f for f in card["facts"] if f["metric"] == "govt_beds_per_lakh")
    assert beds["reference"]["label"] == "India"
    assert beds["vs_reference"] == ("above" if beds["value"] > beds["reference"]["value"] else "below")
    assert "students_per_teacher" in card["lower_is_better"] and "literacy_rate_2011" in card["higher_is_better"]
    assert "rainfall_mm" not in card["higher_is_better"]  # rainfall above the median is not "better"


# ---- 4. fact-check card ------------------------------------------------------------------------
def test_fact_check_card():
    v = metric_values("rice_production")
    out = ok("check_fact", {"metric": "rice_production", "state": "Andhra Pradesh", "claim": "more_than",
                            "other_state": "Punjab"})
    card = out["chart"]
    assert card["kind"] == "factcheck" and card["verdict"] == out["verdict"]
    assert card["claim"] == "Andhra Pradesh has more rice production than Punjab"
    assert card["bars"] == [{"x": "Andhra Pradesh", "y": v["AP"][0]}, {"x": "Punjab", "y": v["PB"][0]}]
    top = ok("check_fact", {"metric": "literacy_rate_2011", "state": "Bihar", "claim": "top_n", "n": 3})["chart"]
    assert top["bars"][-1]["x"] == "Bihar" and len(top["bars"]) >= 6  # top 5 plus the state being checked
    none = ok("check_fact", {"metric": "literacy_rate_2011", "state": "Telangana", "claim": "highest"})
    assert none["chart"]["verdict"] == "CANNOT CHECK"


# ---- 5. India reference ------------------------------------------------------------------------
def test_india_figure_is_a_ratio_of_sums_not_an_average():
    want = db.query("SELECT round(sum(enrolment) / sum(teachers), 1) FROM education "
                    "WHERE start_year = (SELECT max(start_year) FROM education)").rows[0][0]
    assert reference("students_per_teacher") == {"label": "India", "value": want, "kind": "india"}
    beds = db.query("SELECT round(sum(b.govt_beds_total) / sum(p.population_lakh), 1) FROM hospital_beds b "
                    "JOIN population_2022 p USING (state_id)").rows[0][0]
    assert reference("govt_beds_per_lakh")["value"] == beds


def test_totals_use_the_median_state():
    vals = sorted(v for v, _ in metric_values("rice_production").values())
    n = len(vals)
    med = vals[n // 2] if n % 2 else round((vals[n // 2 - 1] + vals[n // 2]) / 2, 2)
    assert reference("rice_production") == {"label": "Median state", "value": med, "kind": "median"}
    for m in METRICS:
        assert reference(m) is not None, m


def test_compare_states_shows_reference_and_above_below():
    out = ok("compare_states", {"metric": "govt_beds_per_lakh", "states": ["Kerala", "Bihar"]})
    ref = out["reference"]
    assert out["chart"]["reference"] == ref and ref["label"] == "India"
    for r in out["rows"]:
        assert r["vs_india"] == ("above" if r["value"] > ref["value"] else "below")


def test_trend_india_line_and_share():
    out = ok("state_trend", {"series": "students_per_teacher", "states": ["Bihar", "Kerala"]})
    india = next(s for s in out["chart"]["series"] if s["name"] == "India")
    assert india["reference"] is True and len(india["points"]) == 5
    rice = ok("state_trend", {"series": "rice_production", "states": ["Uttar Pradesh"]})
    share = rice["states"][0]["summary"]["share_of_all_states_pct"]
    total = db.query("SELECT sum(production_thousand_tonnes) FROM rice_production WHERE crop_year='2024-25'").rows[0][0]
    up = metric_values("rice_production")["UP"][0]
    assert share == round(100 * up / total, 1) and not any(s["name"] == "India" for s in rice["chart"]["series"])


# ---- 6. per person -----------------------------------------------------------------------------
def test_per_person_metrics_match_sql():
    rice = db.query("SELECT r.production_thousand_tonnes, p.population_lakh FROM rice_production r "
                    "JOIN population_2022 p USING (state_id) WHERE r.state_id='PB' AND r.crop_year='2024-25'").rows[0]
    assert metric_values("rice_kg_per_person")["PB"][0] == round(rice[0] * 10 / rice[1], 1)  # kg per person
    for total, per in PER_PERSON.items():
        assert per in METRICS and total in METRICS


def test_compare_states_per_person_flag_and_toggle():
    out = ok("compare_states", {"metric": "schools", "top": 5, "per_person": True})
    assert out["metric"] == "schools_per_lakh" and "population for 2022" in out["note"]
    sw = out["chart"]["switch"]
    assert sw["partner"] == "schools" and sw["partner_label"] == "Totals"
    back = ok("compare_states", {"metric": "schools", "top": 5})["chart"]["switch"]
    assert back["partner"] == "schools_per_lakh" and back["partner_label"] == "Per lakh people"
    assert ok("compare_states", {"metric": "rainfall_mm", "top": 3})["chart"]["switch"]["partner"] is None


# ---- 7. how two metrics relate -----------------------------------------------------------------
def test_pearson_and_strength():
    assert pearson([1, 2, 3, 4], [2, 4, 6, 8]) == pytest.approx(1.0)
    assert pearson([1, 2, 3, 4], [8, 6, 4, 2]) == pytest.approx(-1.0)
    assert pearson([1, 1, 1], [1, 2, 3]) is None
    assert strength(0.7) == "strong positive" and strength(-0.45) == "moderate negative" and strength(0.1) == "very weak"


def test_relate_metrics_matches_the_database():
    out = ok("relate_metrics", {"metric_x": "literacy_rate_2011", "metric_y": "govt_beds_per_lakh"})
    x, y = metric_values("literacy_rate_2011"), metric_values("govt_beds_per_lakh")
    ids = sorted(set(x) & set(y))
    assert out["states"] == len(ids) and "TG" not in ids
    assert out["pearson_r"] == round(pearson([x[i][0] for i in ids], [y[i][0] for i in ids]), 3)
    assert out["strength"] == strength(out["pearson_r"]) and len(out["furthest_from_trend"]) == 3
    assert any("not causation" in n for n in out["notes"]) and any("different periods" in n for n in out["notes"])
    ch = out["chart"]
    assert ch["kind"] == "scatter" and len(ch["points"]) == len(ids) and ch["fit"]["slope"]
    assert "Pick two different" in err("relate_metrics", {"metric_x": "schools", "metric_y": "schools"})
