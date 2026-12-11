"""India Data MCP server 1.0: trends, fact checks, interactive charts, state names in Indian scripts,
the /mcp endpoint inside the AID website, the rate limit that can't be dodged, and usage numbers."""
import json
import re
from pathlib import Path

import anyio
import pytest
from fastapi.testclient import TestClient
from mcp import Client

from app.clientip import client_ip
from app.db import SafeDB
from app.usage import UsageLog
from mcp_server import telemetry
from mcp_server.data import METRICS, SERIES, metric_values, resolve_state, trend_summary
from mcp_server.server import CHART_URI, VERSION, mcp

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


# ---- state names: typos and Indian scripts ------------------------------------------------
@pytest.mark.parametrize("text,code", [
    ("తెలంగాణ", "TG"), ("ఆంధ్రప్రదేశ్", "AP"), ("ఆంధ్ర ప్రదేశ్", "AP"), ("तमिलनाडु", "TN"), ("उत्तर प्रदेश", "UP"),
    ("தமிழ்நாடு", "TN"), ("केरल", "KL"), ("తెలంగాణ రాష్ట్రం", "TG"),
    ("Maharastra", "MH"), ("Telengana", "TG"), ("Chattisgarh", "CT"), ("kerela", "KL"), ("West Bangal", "WB"),
    ("j&k", "JK"), ("A&N Islands", "AN"), ("Daman", "DH"),
])
def test_resolve_state_typos_and_scripts(text, code):
    assert resolve_state(text) == code


def test_every_state_has_a_hindi_name():
    from mcp_server.data import NATIVE_NAMES, states
    assert set(NATIVE_NAMES) == set(states())
    for sid in states():
        assert resolve_state(NATIVE_NAMES[sid][0]) == sid


def test_unknown_script_name_gives_help():
    assert "English name" in err("find_state", {"text": "ఏదో ఊరు"})


# ---- trends -------------------------------------------------------------------------------
def test_state_trend_rice_matches_sql_and_summary():
    out = ok("state_trend", {"series": "rice_production", "states": ["Punjab", "Telangana"], "from_year": 2015})
    pb = next(s for s in out["states"] if s["state_id"] == "PB")
    gold = db.query("SELECT crop_year, production_thousand_tonnes FROM rice_production WHERE state_id='PB' "
                    "AND start_year >= 2015 ORDER BY start_year").rows
    assert [[p["period"], p["value"]] for p in pb["points"]] == gold
    s = pb["summary"]
    assert s["first"]["period"] == "2015-16" and s["last"]["period"] == "2024-25"
    assert s["change"] == round(gold[-1][1] - gold[0][1], 2)
    assert s["peak"]["value"] == max(v for _, v in gold)
    assert out["chart"]["kind"] == "line" and len(out["chart"]["series"]) == 2
    assert "Telangana" in out["note"] and out["sources"][0]["table_name"] == "rice_production"


def test_state_trend_rainfall_explains_missing_states():
    out = ok("state_trend", {"series": "rainfall_mm", "states": ["Uttar Pradesh", "Kerala"]})
    assert [s["state_id"] for s in out["states"]] == ["KL"]
    assert "Uttar Pradesh" in out["note"] and "subdivision" in out["note"]


def test_state_trend_needs_states_and_valid_series():
    assert "Give 1 to 8 states" in err("state_trend", {"series": "schools", "states": []})
    assert err("state_trend", {"series": "wheat", "states": ["Punjab"]})  # not in the enum


def test_every_series_runs():
    for s in SERIES:
        out = ok("state_trend", {"series": s, "states": ["Kerala", "Odisha"]})
        assert out["states"], s


def test_trend_summary_math():
    pts = [{"year": 2010, "period": "2010", "value": 100.0}, {"year": 2012, "period": "2012", "value": 150.0},
           {"year": 2014, "period": "2014", "value": 121.0}]
    s = trend_summary(pts)
    assert s["change"] == 21.0 and s["change_pct"] == 21.0 and s["direction"] == "up"
    assert s["cagr_pct"] == 4.88 and s["peak"]["year"] == 2012 and s["lowest"]["year"] == 2010
    assert trend_summary([]) == {} and "change" not in trend_summary(pts[:1])


# ---- fact checks ---------------------------------------------------------------------------
def test_check_fact_value_true_mostly_false_and_unit_slip():
    up = metric_values("rice_production")["UP"][0]
    assert ok("check_fact", {"metric": "rice_production", "state": "UP", "claim": "value", "value": up})["verdict"] == "TRUE"
    mostly = ok("check_fact", {"metric": "rice_production", "state": "UP", "claim": "value", "value": up * 1.10})
    assert mostly["verdict"] == "MOSTLY TRUE"
    slip = ok("check_fact", {"metric": "rice_production", "state": "UP", "claim": "value", "value": up / 1000})
    assert slip["verdict"] == "FALSE" and "unit mix-up" in slip["explanation"]
    assert slip["official"]["period"] == "2024-25" and "different year" in slip["caveat"]


def test_check_fact_comparisons_and_ranks():
    v = metric_values("rice_production")
    claim = ok("check_fact", {"metric": "rice_production", "state": "Andhra Pradesh", "claim": "more_than",
                              "other_state": "Punjab"})
    assert claim["verdict"] == ("TRUE" if v["AP"][0] > v["PB"][0] else "FALSE")
    assert claim["other"]["state"] == "Punjab"
    top = max(v, key=lambda s: v[s][0])
    assert ok("check_fact", {"metric": "rice_production", "state": top, "claim": "highest"})["verdict"] == "TRUE"
    tg = ok("check_fact", {"metric": "rice_production", "state": "Telangana", "claim": "top_n", "n": 3})
    assert tg["verdict"] == ("TRUE" if tg["official"]["rank"] <= 3 else "FALSE")
    low = ok("check_fact", {"metric": "students_per_teacher", "state": "Kerala", "claim": "lowest"})
    assert "LOWER number is better" in low["explanation"]


def test_check_fact_cannot_check_and_bad_input():
    out = ok("check_fact", {"metric": "literacy_rate_2011", "state": "Telangana", "claim": "value", "value": 66})
    assert out["verdict"] == "CANNOT CHECK" and "2011 boundaries" in out["explanation"]
    assert "needs `value`" in err("check_fact", {"metric": "schools", "state": "Goa", "claim": "value"})
    assert "needs `n`" in err("check_fact", {"metric": "schools", "state": "Goa", "claim": "top_n"})
    assert "Unknown state" in err("check_fact", {"metric": "schools", "state": "Atlantis", "claim": "highest"})


# ---- interactive charts (MCP Apps) -----------------------------------------------------------
def test_chart_tools_point_to_the_chart_app():
    async def go():
        async with Client(mcp) as c:
            tools = {t.name: t for t in (await c.list_tools()).tools}
            res = {str(r.uri): r for r in (await c.list_resources()).resources}
            html = await c.read_resource(CHART_URI)
            return tools, res, html
    tools, res, html = anyio.run(go)
    for name in ("compare_states", "state_trend", "make_chart", "run_sql", "check_fact", "state_profile",
                 "relate_metrics"):
        assert tools[name].meta["ui"]["resourceUri"] == CHART_URI
    assert res[CHART_URI].mime_type == "text/html;profile=mcp-app"
    text = html.contents[0].text
    for method in ("ui/initialize", "ui/notifications/initialized", "ui/notifications/tool-result",
                   "ui/notifications/size-changed", "tools/call"):
        assert method in text
    assert "<script src=" not in text  # self-contained: no outside scripts, works in the sandbox


def test_chart_html_javascript_is_valid(tmp_path):
    import shutil
    import subprocess
    node = shutil.which("node")
    if not node:
        pytest.skip("node not installed")
    html = (Path(__file__).resolve().parent.parent / "mcp_server" / "ui" / "chart.html").read_text(encoding="utf-8")
    js = re.search(r"<script>(.*)</script>", html, re.S).group(1)
    f = tmp_path / "chart.js"
    f.write_text(js, encoding="utf-8")
    subprocess.run([node, "--check", str(f)], check=True)


def test_compare_states_chart_payload_and_switch():
    out = ok("compare_states", {"metric": "govt_beds_per_lakh", "top": 5, "order": "lowest"})
    ch = out["chart"]
    assert ch["kind"] == "bar" and len(ch["series"][0]["points"]) == 5
    assert ch["switch"]["current"] == "govt_beds_per_lakh" and set(ch["switch"]["metrics"]) == set(METRICS)
    vals = [p["y"] for p in ch["series"][0]["points"]]
    assert vals == sorted(vals)
    chosen = ok("compare_states", {"metric": "schools", "states": ["Goa", "Kerala"]})
    assert sorted(chosen["chart"]["switch"]["fixed_states"]) == ["GA", "KL"]
    assert chosen["rows"][0]["rank_all_states"].endswith("(1 = highest)")


def test_make_chart_multi_line_and_errors():
    out = ok("make_chart", {"sql": "SELECT s.state_name, r.crop_year, r.production_thousand_tonnes FROM rice_production r "
                                   "JOIN states s USING (state_id) WHERE state_id IN ('PB','AP') ORDER BY r.start_year",
                            "x": "crop_year", "y": "production_thousand_tonnes", "kind": "line",
                            "series_column": "state_name"})
    assert {s["name"] for s in out["chart"]["series"]} == {"Punjab", "Andhra Pradesh"}
    assert out["vega_lite"]["encoding"]["color"]["field"] == "state_name"
    json.dumps(out["vega_lite"])
    assert "must be numbers" in err("make_chart", {"sql": "SELECT state_id, state_name FROM states", "x": "state_id",
                                                   "y": "state_name"})


def test_about_server():
    out = ok("about_server")
    assert out["version"] == VERSION and out["coverage"]["rice_production"]["period"] == "2024-25"
    assert out["limits"]["read_only"] is True


# ---- trusted client IP ---------------------------------------------------------------------
def test_client_ip_cannot_be_faked(monkeypatch):
    # Not behind a proxy: forwarded headers could be typed by anyone, so only the socket address counts.
    monkeypatch.delenv("RENDER", raising=False)
    monkeypatch.delenv("AID_TRUST_PROXY", raising=False)
    assert client_ip({"x-forwarded-for": "6.6.6.6", "true-client-ip": "7.7.7.7"}, "10.0.0.1") == "10.0.0.1"
    # On Render: Cloudflare sets True-Client-IP; Render appends the real IP at the END of X-Forwarded-For
    # (the first value is whatever the caller typed).
    monkeypatch.setenv("RENDER", "true")
    assert client_ip({"x-forwarded-for": "1.2.3.4, 203.0.113.9"}, "10.0.0.1") == "203.0.113.9"
    assert client_ip({"true-client-ip": "198.51.100.7", "x-forwarded-for": "1.2.3.4"}) == "198.51.100.7"
    assert client_ip({"true-client-ip": "not-an-ip", "x-forwarded-for": "garbage"}, "10.0.0.1") == "10.0.0.1"
    assert client_ip({}, None) == "?"


# ---- /mcp inside the AID website -------------------------------------------------------------
HEADERS = {"accept": "application/json, text/event-stream", "content-type": "application/json",
           "mcp-protocol-version": "2025-11-25"}


def rpc(client, method, params=None, i=1, headers=None):
    return client.post("/mcp", headers={**HEADERS, **(headers or {})},
                       json={"jsonrpc": "2.0", "id": i, "method": method, "params": params or {}})


@pytest.fixture()
def site(monkeypatch, tmp_path):
    monkeypatch.setenv("AID_USAGE_SQLITE", str(tmp_path / "usage.sqlite"))
    import importlib

    import app.api as api
    importlib.reload(api)
    with TestClient(api.app) as c:
        yield c, api


def test_mcp_served_by_the_website(site):
    c, _ = site
    init = rpc(c, "initialize", {"protocolVersion": "2025-11-25", "capabilities": {},
                                 "clientInfo": {"name": "pytest", "version": "1"}})
    assert init.status_code == 200, init.text
    assert init.json()["result"]["serverInfo"]["name"] == "india-data"
    tools = rpc(c, "tools/list", i=2)
    assert tools.status_code == 200, tools.text
    assert len(tools.json()["result"]["tools"]) == 12
    r = rpc(c, "tools/call", {"name": "find_state", "arguments": {"text": "తెలంగాణ"}}, i=3)
    assert r.json()["result"]["structuredContent"] == {"state_id": "TG", "state_name": "Telangana"}
    assert c.get("/api/health").status_code == 200  # the website still works next to /mcp


def test_mcp_refuses_unknown_host(site):
    c, _ = site
    r = c.post("/mcp", headers={**HEADERS, "host": "evil.example.com"},
               json={"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}})
    assert r.status_code == 421


def test_mcp_rate_limit_ignores_fake_forwarded_for(site, monkeypatch):
    c, api = site
    monkeypatch.setenv("RENDER", "true")  # behave like Render: forwarded headers come from its proxy
    from mcp_server import web
    limiter = next(m for m in api.app.user_middleware if m.cls.__name__ == "Dispatch")
    assert limiter  # /mcp goes through the Dispatch middleware
    monkeypatch.setattr(web, "_rate", lambda: 3)
    import importlib
    importlib.reload(api)
    with TestClient(api.app) as c2:
        codes = [rpc(c2, "tools/list", i=n, headers={"x-forwarded-for": f"9.9.9.{n}, 203.0.113.5"}).status_code
                 for n in range(5)]
    assert codes[:3] == [200, 200, 200] and codes[3:] == [429, 429]
    monkeypatch.delenv("RENDER")
    importlib.reload(api)
    with TestClient(api.app) as c3:  # not behind a proxy: a new fake header each time still can't dodge the limit
        codes = [rpc(c3, "tools/list", i=n, headers={"x-forwarded-for": f"8.8.8.{n}"}).status_code for n in range(5)]
    assert codes[3:] == [429, 429]


def test_tool_calls_are_counted_without_arguments(site):
    c, api = site
    rpc(c, "tools/call", {"name": "run_sql", "arguments": {"sql": "SELECT 'secret-text' AS x"}}, i=1)
    rpc(c, "tools/call", {"name": "run_sql", "arguments": {"sql": "DROP TABLE states"}}, i=2)
    for _ in range(50):  # the writer thread saves in the background
        s = c.get("/api/mcp/stats").json()
        if s["tool_calls"] >= 2:
            break
        anyio.run(anyio.sleep, 0.05)
    assert s["tool_calls"] == 2 and s["ok"] == 1 and s["by_tool"] == {"run_sql": 2}
    assert "secret-text" not in json.dumps(s)


def test_usage_log_mcp_stats(tmp_path):
    u = UsageLog(url="", sqlite_path=tmp_path / "u.sqlite")
    for i in range(10):
        u.log_mcp_call("compare_states", ok=i != 0, ms=10 * (i + 1), client="claude-ai")
    s = u.mcp_stats()
    assert s["tool_calls"] == 10 and s["success_pct"] == 90.0 and s["median_ms"] == 60
    assert s["by_client"] == {"claude-ai": 10}


def test_telemetry_record_logs_a_line(caplog):
    with caplog.at_level("INFO", logger="india_data.mcp"):
        telemetry.record("state_trend", True, 12.3, "claude-ai")
    assert "tool=state_trend ok=1" in caplog.text


# ---- benchmark report ------------------------------------------------------------------------
def test_benchmark_report_has_categories_and_tools(tmp_path, monkeypatch):
    from evals import run_mcp_evals as r
    monkeypatch.setattr(r, "HERE", tmp_path)
    score = r.report([
        {"id": "a", "category": "ranking", "pass": True, "why": "match", "tool_calls": 1, "tools": ["compare_states"],
         "seconds": 1.0, "answer": ""},
        {"id": "b", "category": "refuse", "pass": False, "why": "no refusal", "tool_calls": 2,
         "tools": ["run_sql", "run_sql"], "seconds": 2.0, "answer": ""},
    ])
    assert score == "1/2"
    md = next(tmp_path.glob("results/mcp_*.md")).read_text(encoding="utf-8")
    assert "| ranking | 1/1 (100%) |" in md and "| run_sql | 2 |" in md and "Average tool calls per question: 1.5" in md


def test_benchmark_uses_all_questions():
    from evals.run_evals import load
    assert len(load()) >= 105


# ---- one-click Claude Desktop bundle -----------------------------------------------------------
def test_build_mcpb_bundle(tmp_path, monkeypatch):
    import importlib.util
    import zipfile
    script = Path(__file__).resolve().parent.parent / "scripts" / "build_mcpb.py"
    spec = importlib.util.spec_from_file_location("build_mcpb", script)
    b = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(b)
    monkeypatch.setattr(b, "DIST", tmp_path)
    out = b.build()
    z = zipfile.ZipFile(out)
    names = set(z.namelist())
    assert {"manifest.json", "pyproject.toml", "icon.png", "data/aid.duckdb", "mcp_server/__main__.py",
            "mcp_server/ui/chart.html", "app/db.py", "etl/states.py", "knowledge/definitions.md"} <= names
    m = json.loads(z.read("manifest.json"))
    assert m["manifest_version"] == "0.4" and m["version"] == VERSION and m["server"]["type"] == "uv"
    assert len(m["tools"]) == 12 and all(t["description"] for t in m["tools"])
    assert ">=3.11" in z.read("pyproject.toml").decode()  # duckdb 2 needs Python 3.11+


def test_registry_server_json_matches_version():
    s = json.loads((Path(__file__).resolve().parent.parent / "server.json").read_text(encoding="utf-8"))
    assert s["version"] == VERSION and s["name"] == "io.github.elijaharasavilli/india-data"
    assert s["remotes"][0] == {"type": "streamable-http", "url": "https://ask-indias-data.onrender.com/mcp"}
    assert len(s["description"]) <= 100
