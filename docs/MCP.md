# India Data MCP server

AID's official Indian datasets as tools that **any AI assistant** can use: claude.ai, Claude Desktop,
ChatGPT, Cursor, VS Code or your own agent. Ask Claude *"How did rice production change in Punjab and
Telangana since 2010?"* and it calls these tools, gets real numbers from the RBI tables, draws an
**interactive chart right in the chat**, and cites the source.

Same read-only database and the same 4 safety layers as AID. Nothing can be changed or deleted.

## Connect it (pick one)

| Where | How |
|---|---|
| **claude.ai** (web, phone) | Settings → Connectors → Add custom connector → `https://ask-indias-data.onrender.com/mcp` |
| **Claude Desktop, one click** | Download `india-data.mcpb` (GitHub Actions → latest CI run → Artifacts, or build it: `python scripts/build_mcpb.py`) and double-click it → Install |
| **Claude Desktop, manual** | Settings → Developer → Edit Config, add the JSON below |
| **Cursor, VS Code, others** | Use the URL above (Streamable HTTP), or the stdio command below |

```json
{
  "mcpServers": {
    "india-data": {
      "command": "C:\\Projects\\Ask-Indias-Data\\.venv\\Scripts\\python.exe",
      "args": ["C:\\Projects\\Ask-Indias-Data\\mcp_server\\__main__.py"]
    }
  }
}
```

On Mac or Linux use `.venv/bin/python` and forward slashes. Quick check that everything works:
`python -m mcp_server --check`.

## Tools (12)

| Tool | What it does | Shows in Claude |
|---|---|---|
| `compare_states` | Rank or compare states on 23 metrics (rice, rainfall, schools, teachers, students per teacher, hospitals, beds per lakh, 3 vaccines, literacy, female literacy, sex ratio, child sex ratio, population, and per-person versions). Each row has its period, its rank among all states, and whether it is above or below India. `per_person=true` turns a total into a fair per-person figure. | Bar chart with an India (or median state) line, **India map**, table; switch metric, Top N, order, or totals / per lakh people right in the chart |
| `state_trend` | A number over the years for up to 8 states (rice since 2004-05, rainfall since 2000, schools/enrolment/teachers since 2021-22): first, last, % change, yearly growth rate (CAGR), best and worst year, share of all states. | Line chart (with a dashed India line for students per teacher) |
| `check_fact` | A verdict on one claim: a number, a comparison, "highest", "lowest" or "top 5". TRUE / MOSTLY TRUE / FALSE / CANNOT CHECK, with the official number, period and source. Spots unit mix-ups. | **Fact-check card**: big verdict badge, the claim, the numbers side by side |
| `state_profile` | Every key number for one state (18 to 23), each with unit, period, rank and the India figure. | **State card**: rank badges, a rank meter, ▲▼ vs India (green / red only where higher or lower is clearly better) |
| `relate_metrics` | Do two numbers move together across states? Pearson r, Spearman rho, strength in words, the states furthest from the trend, and a reminder that correlation is not causation. | Scatter chart with a trend line |
| `run_sql` | One safe, read-only `SELECT` for anything else. | Drawn automatically: years → line chart, one row per state → bar chart and map, otherwise a table |
| `make_chart` | A chart from any safe query (bar, line, several lines), plus a Vega-Lite spec for other apps. | Line or bar chart |
| `find_state` | Any spelling, typo or script: "TAMILNADU", "Orissa", "tg", "Maharastra", "తెలంగాణ", "तमिलनाडु", "தமிழ்நாடு". | |
| `list_datasets`, `describe_dataset` | What exists: tables, columns, units, periods, sources, sample rows. | |
| `search_definitions` | Definitions and caveats from the knowledge base (BM25). | |
| `about_server` | Version, data periods, limits and public usage numbers. | |

**The India line is honest:** where it can be computed from the same tables it is the real all-India figure, a ratio of
sums (all beds ÷ all people), never an average of state ratios. For totals and survey percentages it is the median
state, and the chart says so.

Every chart, map and card works in light and dark mode and on a phone, has a Table view and Copy CSV, and links
its sources. Apps without MCP Apps support still get the full numbers as text and JSON.

**Prompts:** `state_report`, `compare_two_states`, `check_claim` (fact-check a WhatsApp forward), `trend_story`.
**Tip:** Claude picks the tool. If you want a specific view, say so: "show it on the map", "as a chart", "fact-check".
**Resources:** `aid://schema`, `aid://sources`, `aid://metrics`, and the chart app `ui://india-data/chart.html`.

Every answer carries its **unit, period and source**, and the tools warn about traps: Telangana inside Andhra
Pradesh in Census 2011, rainfall published per IMD subdivision, "lower is better" for students per teacher.

## How it runs on the internet

```mermaid
flowchart LR
    C[claude.ai / ChatGPT / Cursor] -- Streamable HTTP --> R[Render free service]
    subgraph R[One Render service]
      W[AID website + API] --- M["/mcp: India Data MCP server"]
    end
    M --> D[(DuckDB, read-only)]
    M -. tool name, ok, ms .-> N[(Neon Postgres usage log)]
    K[GitHub Action every 10 min] -- keeps awake --> R
```

- **One service, not two.** `/mcp` is served by the AID website itself, so it uses no extra free hours and the
  existing keep-awake action keeps both warm (no 50-second cold start for Claude).
- **Rate limit that can't be dodged:** 60 requests a minute per visitor. The visitor IP comes from Cloudflare's
  `True-Client-IP` (Render sits behind Cloudflare), not from the first `X-Forwarded-For` value, which any caller
  can fake. Forwarded headers are only trusted behind Render's proxy (or with `AID_TRUST_PROXY=1`).
- **DNS-rebinding protection:** only the site's own host name is accepted (Render's `RENDER_EXTERNAL_HOSTNAME`
  is picked up by itself; add others in `AID_MCP_ALLOWED_HOSTS`). Request bodies over 256 KB are refused.
- **Usage numbers and logs:** every tool call writes one log line (tool, ok, ms, which app) and, on a background
  thread, one row in the usage database. Never the arguments. Public totals: **`/api/mcp/stats`**.
- **Errors:** set `SENTRY_DSN` to get crash reports in Sentry (free plan).

| Setting | Default | What it does |
|---|---|---|
| `AID_MCP` | `1` | `0` turns `/mcp` off |
| `AID_MCP_RATE_PER_MIN` | `60` | requests per minute per visitor |
| `AID_MCP_ALLOWED_HOSTS` | (Render host) | extra public host names, comma-separated |
| `AID_MCP_MAX_ROWS` | `200` | rows per query |
| `AID_MCP_USAGE` | `1` | `0` stops saving usage rows |
| `AID_TRUST_PROXY` | auto | trust forwarded IP headers (on by itself on Render) |
| `SENTRY_DSN` | (none) | send errors to Sentry |

On another host, `python -m mcp_server --http` runs the server alone (with `/health` and `/stats`).

## Listed in the official MCP Registry

`server.json` describes the public server for [registry.modelcontextprotocol.io](https://registry.modelcontextprotocol.io).
To publish or update it (after the live URL works):

```
mcp-publisher login github
mcp-publisher publish
```

Bump `version` in `server.json` (and `VERSION` in `mcp_server/server.py`) before each new publish.

## Benchmark

`python -m evals.run_mcp_evals` gives an AI **only the MCP tools** and asks all 105 AID benchmark questions.
Its final SQL is re-run by the server and scored exactly like the main AID benchmark (golden SQL, execution
accuracy, trap questions must be refused). The report shows the score by category and which tools the AI chose.
Options: `--limit 20` for a quick run, `--category refuse`, `--only rice`. Needs `AID_API_KEY` (free Gemini key).

## Tests

94 MCP tests (`tests/test_mcp_server.py`, `tests/test_mcp_v1.py`, `tests/test_mcp_v11.py`): every tool, prompt and resource over the
real MCP protocol; 8 kinds of unsafe SQL; trends against the database; fact-check verdicts and unit slips;
state names in Hindi, Telugu and Tamil and with typos; the chart app (its protocol messages and a JavaScript
syntax check); `/mcp` inside the website over HTTP; DNS-rebinding refusal; the rate limit with fake IP headers;
usage counting without arguments; the one-click bundle; the India figures against SQL; per-person metrics;
correlation maths; which chart `run_sql` picks; the map covering all 36 states; and all golden benchmark
queries through `run_sql`.

## Interview talking points

- **Why tools, not just `run_sql`?** Ready-made metrics carry the right unit, period and denominator, so a model
  can't divide beds by 2011 population or add rainfall mm across subdivisions. `run_sql` stays for everything else.
- **Charts even when the AI picks the "wrong" tool.** Claude sometimes answers a trend question with plain SQL.
  Clear tool descriptions steer it to the chart tools, and `run_sql` now draws its own result too.
- **An honest India line:** a ratio of sums where possible, the median state otherwise, and it says which.
- **Fact-checking is a tool, not a prompt.** The verdict is computed from the database (with a tolerance and a
  unit-slip check), so the model can't talk itself into "TRUE".
- **Errors are for the model.** A refused or broken query returns a clear message instead of a crash, so the AI fixes it.
- **Charts inside the chat (MCP Apps).** One self-contained HTML file, no outside scripts, themed by the host;
  the chart can call `compare_states` itself when you switch metric.
- **Found and fixed a security bug:** the first version rate-limited by the first `X-Forwarded-For` value, which
  the caller controls. Now it uses Cloudflare's header and trusts forwarded headers only behind a known proxy.
- **One service instead of two** on Render's free plan: no extra hours, one keep-awake ping, no cold start.
- **Measured, not assumed.** The same 105-question benchmark, now through MCP, with a per-category report.
