"""The India Data MCP server, tested over the real MCP protocol (in-memory client, no AI key needed).
New in 1.0 (trends, fact checks, charts, HTTP, usage numbers) is tested in test_mcp_v1.py."""
import json

import anyio
import pytest
from mcp import Client

from app.db import SafeDB
from evals.run_evals import load
from mcp_server.server import METRICS, mcp, resolve_state, tables_in

db = SafeDB()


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


# ---- discovery ---------------------------------------------------------------
def test_lists_all_tools_prompts_and_resources():
    async def go():
        async with Client(mcp) as c:
            tools = {t.name: t for t in (await c.list_tools()).tools}
            prompts = {p.name for p in (await c.list_prompts()).prompts}
            res = {str(r.uri) for r in (await c.list_resources()).resources}
            schema = await c.read_resource("aid://schema")
            return tools, prompts, res, schema
    tools, prompts, res, schema = anyio.run(go)
    assert set(tools) == {"list_datasets", "describe_dataset", "find_state", "run_sql", "compare_states",
                          "state_profile", "state_trend", "check_fact", "search_definitions", "make_chart",
                          "about_server", "relate_metrics"}
    assert all(t.annotations and t.annotations.read_only_hint for t in tools.values())
    assert set(tools["compare_states"].input_schema["properties"]["metric"]["enum"]) == set(METRICS)
    assert prompts == {"state_report", "compare_two_states", "check_claim", "trend_story"}
    assert res == {"aid://schema", "aid://sources", "aid://metrics", "ui://india-data/chart.html"}
    assert "rice_production" in schema.contents[0].text


def test_list_datasets_has_every_table_with_source():
    out = ok("list_datasets")
    names = {t["table"] for t in out["tables"]}
    assert {"rice_production", "rainfall", "education", "hospital_beds", "vaccination", "census_2011"} <= names
    rice = next(t for t in out["tables"] if t["table"] == "rice_production")
    assert rice["rows"] > 500 and "thousand tonnes" in rice["units"]


def test_describe_dataset_and_unknown_table():
    out = ok("describe_dataset", {"table": "education", "sample_rows": 2})
    assert {"state_id", "academic_year", "teachers"} <= {c["name"] for c in out["columns"]}
    assert out["sample"]["row_count"] == 2 and out["sources"][0]["table_name"] == "education"
    assert "No table named" in err("describe_dataset", {"table": "wheat; DROP TABLE states"})


# ---- states ------------------------------------------------------------------
@pytest.mark.parametrize("text,code", [("tg", "TG"), ("TAMILNADU", "TN"), ("Orissa", "OR"), ("NCT of Delhi", "DL"),
                                       ("andhra", "AP"), ("Kerala", "KL"), ("pondicherry", "PY")])
def test_resolve_state(text, code):
    assert resolve_state(text) == code


def test_find_state_suggests_and_lists():
    assert ok("find_state", {"text": "Orissa"}) == {"state_id": "OR", "state_name": "Odisha"}
    assert ok("find_state", {"text": "Andhr"})["state_id"] == "AP"  # typos are understood
    assert "Did you mean" in err("find_state", {"text": "Andhrx Prdsh Zone"})
    assert "Unknown state" in err("find_state", {"text": "Atlantis"})
    assert len(ok("find_state")["states"]) == 36


# ---- safety: same 4 layers as AID ----------------------------------------------
@pytest.mark.parametrize("sql", [
    "DROP TABLE states", "DELETE FROM rice_production", "SELECT 1; DROP TABLE states",
    "COPY states TO 'x.csv'", "INSTALL httpfs", "SELECT * FROM read_csv('/etc/passwd')",
    "ATTACH 'x.db' AS x", "SET enable_external_access = true",
])
def test_run_sql_refuses_unsafe(sql):
    msg = err("run_sql", {"sql": sql})
    assert msg  # clear message the AI can read, not a crash
    assert db.query("SELECT count(*) FROM states").rows[0][0] == 36


def test_run_sql_bad_column_gives_readable_error():
    assert "SQL error" in err("run_sql", {"sql": "SELECT wheat FROM rice_production"})


def test_run_sql_returns_rows_and_sources():
    out = ok("run_sql", {"sql": "SELECT s.state_name, r.production_thousand_tonnes FROM rice_production r "
                                "JOIN states s USING (state_id) WHERE crop_year='2024-25' ORDER BY 2 DESC LIMIT 1"})
    assert out["rows"] == [["Uttar Pradesh", 20758.7]]
    assert [s["table_name"] for s in out["sources"]] == ["rice_production"]


def test_run_sql_caps_rows():
    out = ok("run_sql", {"sql": "SELECT * FROM rainfall"})
    assert out["row_count"] == 200 and out["truncated"] is True


def test_tables_in_finds_view_source():
    assert set(tables_in("select * from rainfall_state join states using(state_id)")) == {"rainfall_state", "rainfall", "states"}


# ---- ready-made tools ------------------------------------------------------------
def test_compare_states_ranking_matches_sql():
    out = ok("compare_states", {"metric": "rice_production", "top": 3})
    gold = db.query("SELECT state_id, production_thousand_tonnes FROM rice_production WHERE crop_year='2024-25' "
                    "ORDER BY 2 DESC LIMIT 3").rows
    assert [[r["state_id"], r["value"]] for r in out["rows"]] == gold
    assert out["rows"][0]["period"] == "2024-25" and out["unit"] == "thousand tonnes"


def test_compare_states_chosen_states_and_missing_note():
    out = ok("compare_states", {"metric": "literacy_rate_2011", "states": ["Telangana", "Kerala"]})
    assert "Telangana" in out["note"] and "2011 boundaries" in out["note"]
    out = ok("compare_states", {"metric": "govt_beds_per_lakh", "states": ["Kerala", "UP"], "order": "lowest"})
    assert [r["state_id"] for r in out["rows"]] == sorted(["KL", "UP"], key=lambda s: next(
        r["value"] for r in out["rows"] if r["state_id"] == s))
    assert {s["table_name"] for s in out["sources"]} == {"hospital_beds", "population_2022"}


def test_every_metric_runs():
    for m in METRICS:
        out = ok("compare_states", {"metric": m, "top": 2})
        assert out["rows"], m


def test_state_profile_telangana_notes():
    out = ok("state_profile", {"state": "Telangana"})
    assert out["state_name"] == "Telangana"
    rice = next(f for f in out["facts"] if f["metric"] == "rice_production")
    assert rice["period"] == "2024-25" and rice["rank"].startswith("2 of")
    assert any("Census 2011" in n for n in out["notes"])


def test_search_definitions():
    out = ok("search_definitions", {"query": "pupil teacher ratio"})
    assert out["passages"][0]["title"].startswith("Pupil-teacher ratio")


def test_make_chart_builds_valid_spec():
    out = ok("make_chart", {"sql": "SELECT crop_year, production_thousand_tonnes FROM rice_production WHERE state_id='PB' "
                                   "ORDER BY start_year", "x": "crop_year", "y": "production_thousand_tonnes", "kind": "line"})
    spec = out["vega_lite"]
    assert spec["mark"]["type"] == "line" and len(spec["data"]["values"]) == out["row_count"] > 10
    json.dumps(spec)  # must be plain JSON
    assert "not in the result" in err("make_chart", {"sql": "SELECT 1 AS a", "x": "a", "y": "b"})


def test_check_claim_prompt():
    async def go():
        async with Client(mcp) as c:
            return await c.get_prompt("check_claim", {"claim": "AP grows more rice than Punjab"})
    text = anyio.run(go).messages[0].content.text
    assert "AP grows more rice than Punjab" in text and "MISLEADING" in text


# ---- benchmark plumbing: every golden query works through the MCP run_sql tool ------
def test_all_golden_queries_work_through_mcp():
    for it in load():
        if "golden" not in it:
            continue
        out = ok("run_sql", {"sql": it["golden"]})
        assert out["rows"] == db.query(it["golden"]).rows, it["id"]


def test_mcp_benchmark_loop_with_scripted_model(monkeypatch):
    """The benchmark runner works end to end: tool call over MCP, final answer, SQL re-run, scoring."""
    from evals import run_mcp_evals as r
    monkeypatch.setenv("AID_EVAL_PAUSE", "0")
    sql = ("SELECT s.state_name, r.production_thousand_tonnes FROM rice_production r JOIN states s USING (state_id) "
           "WHERE crop_year='2024-25' ORDER BY 2 DESC LIMIT 1")

    class Scripted:
        def __init__(self):
            self.step = 0

        def chat(self, messages, tools):
            self.step += 1
            assert any(t["function"]["name"] == "compare_states" for t in tools)
            if self.step == 1:
                return {"content": None, "tool_calls": [{"id": "1", "name": "run_sql", "arguments": json.dumps({"sql": sql})}]}
            assert "Uttar Pradesh" in messages[-1]["content"]  # the tool result reached the model
            return {"content": None, "tool_calls": [{"id": "2", "name": "final_answer", "arguments": json.dumps(
                {"answer": "Uttar Pradesh, 20758.7 thousand tonnes in 2024-25 (RBI).", "sql": sql})}]}

    items = [i for i in load() if i["id"] in ("rice-top1-2024", "trap-wheat")]
    results = anyio.run(r.run, items, Scripted)
    by = {x["id"]: x for x in results}
    assert by["rice-top1-2024"]["pass"] and by["rice-top1-2024"]["tool_calls"] == 1
    assert not by["trap-wheat"]["pass"]  # answering a trap question with a number must fail
