<div align="center">

# AID · Ask India's Data

**Ask questions about official Indian government data in plain English.**
An AI agent writes the SQL, runs it on a read-only database, fixes its own mistakes,
looks up definitions, and answers with a chart, a map, the exact query and the source.

[![CI](https://github.com/elijaharasavilli/Ask-Indias-Data/actions/workflows/ci.yml/badge.svg)](https://github.com/elijaharasavilli/Ask-Indias-Data/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.12-0b0b0c?logo=python&logoColor=C6F432)
![FastAPI](https://img.shields.io/badge/FastAPI-SSE-0b0b0c?logo=fastapi&logoColor=C6F432)
![DuckDB](https://img.shields.io/badge/DuckDB-read--only-0b0b0c?logo=duckdb&logoColor=C6F432)
![React](https://img.shields.io/badge/React-18-0b0b0c?logo=react&logoColor=C6F432)
![Tests](https://img.shields.io/badge/tests-242%20passing-C6F432?labelColor=0b0b0c)

<img src="docs/hero.jpg" alt="AID home page" width="100%" />

</div>

### 🎬 Demo (71 s, with voiceover)

https://github.com/user-attachments/assets/096434e6-e886-401c-9031-4665e12a51fd

## What it does

> **"Which 5 states produced the most rice in 2024-25?"**
> Uttar Pradesh produced 20.8 million tonnes, followed by Telangana (17.4), West Bengal (16.0), Punjab (14.4) and Chhattisgarh (10.4).
> *Source: RBI Handbook of Statistics on Indian States, Table 58 (Ministry of Agriculture).*

| Live agent steps, chart and source | India as a 3D tile map |
|---|---|
| <img src="docs/answer.jpg" alt="Answer with chart" /> | <img src="docs/map.jpg" alt="3D tile map of beds per lakh" /> |
| **Definitions from the knowledge base (RAG)** | **Mobile** |
| <img src="docs/rag.jpg" alt="RAG answer" /> | <img src="docs/mobile-answer.jpg" alt="Mobile" width="260" /> |

## 🔌 Use it from Claude or any AI assistant (MCP server)

The same data is also an **MCP server** at `https://ask-indias-data.onrender.com/mcp`, so claude.ai, Claude Desktop,
ChatGPT, Cursor or VS Code can use it directly. 12 tools: rank states on 23 metrics, **trends over the years**,
**fact-check a claim** (TRUE / FALSE card with the official number), state profile cards, how two numbers relate,
and safe SQL. Answers show up **inside Claude** as interactive charts, an **India map**, state cards and fact-check
cards (MCP Apps), always with the India figure for comparison. State names work in English, Hindi, Telugu and Tamil.

Add it in claude.ai → Settings → Connectors → Add custom connector, or install `india-data.mcpb` in Claude Desktop
with one click. Details, tools and setup: **[docs/MCP.md](docs/MCP.md)** · public usage numbers: `/api/mcp/stats`.

## Why you can trust the answers

| Problem with AI + data | What AID does |
|---|---|
| Models invent numbers | The model only writes SQL. **The server re-runs the final query itself**, so every chart value comes from the database. Charts that reference non-existent columns are not drawn. |
| AI-written SQL can be dangerous | **4 layers:** read-only database, file/network access locked off, only one `SELECT` allowed (checked with DuckDB's own parser), row and time limits per query. |
| SQL errors | The error goes back to the agent, which **fixes its own query** (tested). |
| Definitions get made up | Definitions, units and caveats live in a **knowledge base the agent searches (BM25 retrieval)**; cited passages are matched to real ones. |
| "Confidently wrong" | It says when the data can't answer (wheat isn't loaded, private hospitals aren't covered, Telangana didn't exist in 2011). |
| Free AI tiers are slow and rate-limited | Repeated questions come back **instantly from an answer cache** (no AI call); when a model is busy the agent **switches at once to another model or a second provider** (Gemini, then Groq, each with its own free quota), and only if all are busy waits with a **live countdown**. |
| "Seems to work" | A **105-question benchmark** with hand-checked golden SQL, scored by execution accuracy: 33 dev questions plus a **72-question holdout set the agent was never tuned on**, including trap, knowledge, and Hindi and Telugu questions. |
| "Nobody knows how it does with real users" | Every question on the live site is logged (no names) with speed and errors, visitors can mark answers right or wrong, and wrong answers become new test questions. Public numbers: `/api/stats`. |

## One state, one page

Ask *"Give me a brief on Odisha"* or pick a state on the start page. You get one printable sheet: people, health, schools,
farming and rain, the rank among all states, the middle state, the trend and a source for every number
([example](https://ask-indias-data.onrender.com/?brief=OR)). It takes no AI: every number is a reviewed query, and missing data is
said, not filled in. It also knows the traps. Andhra Pradesh's rice chart starts in 2010-11, because earlier years include Telangana.

## Benchmark results

**See all 105 questions yourself: [ask-indias-data.onrender.com/?tests](https://ask-indias-data.onrender.com/?tests).** Each one shows the
right answer from the database and the checked query, and one click asks AID the same thing.

| Question set | Questions | Correct | Date |
|---|---|---|---|
| Dev (written while building) | 33 | 33 | 9 Dec 2026 |
| **Holdout (written after it was finished, never tuned on)** | **72** | **72** | 11 Dec 2026 |

Scored by execution accuracy against hand checked golden SQL. The holdout includes 7 trap questions the data
can't answer, joins across tables, census questions, and 6 questions in Hindi and Telugu.
Model: gemini-3.8-flash with fallbacks, free tier, run in parts because of daily limits.
When a test failed, the agent's answer was read first (`python -m evals.show_fails`); the scorer was only
changed when the answer was really right (for example, "compare A and B" now accepts either order).

## Data: 7 official sources, 36 states and UTs

| Table | Source | Period |
|---|---|---|
| `rice_production` | RBI Handbook T58 (Ministry of Agriculture) | 2004-05 to 2024-25 |
| `rainfall` | RBI Handbook T102 (IMD), by meteorological subdivision | 2000 to 2024 |
| `education` | UDISE+ (Ministry of Education): schools, enrolment, teachers, PTR | 2021-22 to 2025-26 |
| `hospital_beds` | RBI Handbook T17 (CBHI): government hospitals and beds | 31 Dec 2022 |
| `vaccination` | NFHS-5 via MoSPI *Children in India 2025* | 2019-21 |
| `census_2011` | Census of India 2011, Primary Census Abstract | 2011 |
| `population_2022` | NCRB projected population (lakh) | 2022 |

**The cleaning decisions that matter:**
- **One key per state.** "TAMILNADU", "NCT OF DELHI" and "A&N Islands" all map to ISO 3166-2:IN codes. An unknown name fails the build instead of silently dropping rows.
- **Rainfall is not per state.** IMD publishes it per subdivision (East/West UP, Coastal Andhra/Rayalaseema, Assam & Meghalaya…). A state gets one value only when a subdivision maps one-to-one; millimetres are never added up.
- **Boundaries change.** Census 2011 Andhra Pradesh includes Telangana and J&K includes Ladakh, so those rows are flagged and left out of 2011-vs-today comparisons.
- **Periods stay honest.** Crop years, academic years, calendar years and snapshot dates are separate columns, and answers say which period each number comes from.
- `ALL INDIA` roll-ups are removed; `.` (not applicable) and `-` (not available) become NULL, never 0.

The original RBI and MoSPI files are kept unmodified in `data/raw/`, which their terms allow with acknowledgement (see [`data/raw/SOURCES.md`](data/raw/SOURCES.md)). The Census file is not redistributed, because the Registrar General asks for permission first, so `scripts/download_data.py` fetches it from censusindia.gov.in and checks every download is a real Excel file.

## Architecture

```mermaid
flowchart LR
    U[React UI] -- question + history --> A[FastAPI /api/ask]
    A -- SSE: steps, SQL, rows --> U
    A --> G[Agent loop]
    G <--> P[Pointsman gateway /gw<br/>failover + answer checks]
    P <--> L[LLM: Gemini / Groq / OpenAI<br/>OpenAI-compatible API]
    G -- run_sql --> D[(DuckDB<br/>read-only)]
    G -- search_docs --> K[Knowledge base<br/>BM25]
    G -- final_answer --> V[Server re-runs final SQL]
    V --> D
    E[ETL: Excel/CSV to clean tables] --> D
```

| Path | What it is |
|---|---|
| `etl/` | Cleaning, the state crosswalk, the database build |
| `app/db.py` | Safe, parallel, read-only query execution |
| `app/catalog.py` | Table, unit and period descriptions given to the model |
| `app/knowledge.py`, `knowledge/` | BM25 retrieval over definitions and caveats (RAG) |
| `app/agent.py` | Tool-calling loop: `run_sql`, `search_docs`, `final_answer`, with follow-up memory |
| `app/brief.py` | The one-page state brief: nine reviewed measures with rank, middle state and trends, no AI |
| `app/questions.py` | The public test page: all questions, checked queries and true answers |
| `app/gateway.py` | Puts [Pointsman](https://github.com/elijaharasavilli/pointsman) in front of the models: mounted at `/gw`, keeps one model per question, logs every call |
| `app/demo.py` | 7 reviewed examples that run with no API key |
| `app/api.py` | FastAPI: streaming answers, insights, table explorer, per-IP rate limit (real visitor IP, `app/clientip.py`), and the MCP server at `/mcp` |
| `mcp_server/` | MCP server: 12 tools, 4 prompts, chart / map / card app (MCP Apps), usage log, one-click `.mcpb` build (`scripts/build_mcpb.py`) ([docs/MCP.md](docs/MCP.md)) |
| `frontend/` | React + Vite + Recharts: 3D tile map drawn with plain SVG maths (one layer = one real unit), agent timeline, chart/map/table/SQL tabs, ⌘K palette, share links, CSV export, 11 tests |
| `evals/` | 105-question benchmark (dev + holdout), runner, model comparison, feedback review, and the same benchmark through MCP (`run_mcp_evals.py`) |
| `tests/` | 214 tests: MCP server over the real protocol and over HTTP (94), data vs official figures, usage log and feedback, SQL attacks, agent loop with a fake model, real client against a fake OpenAI server, parallel queries, retrieval quality, API, eval scorer |

## Tested under chaos

AID's AI client is tested with [ChaosLLM](https://github.com/elijaharasavilli/chaosllm), my chaos-testing tool
for LLM apps. It injects rate limits, outages, hangs, retired models and broken tool calls. The first run found
two real bugs, both fixed and now covered by tests:

- a **retired model (404)** ended the question instead of switching to the next model, which is exactly what
  happened in production when `gemini-2.5-flash` was retired
- a **200 reply with no choices** crashed with `IndexError` instead of being retried

## Every AI call goes through Pointsman

The live site sends its AI calls through [Pointsman](https://github.com/elijaharasavilli/pointsman), my LLM gateway.
It runs inside this same service at `/gw`, so it costs no extra hosting. When Gemini is busy, slow or sends a broken
tool call, Pointsman switches to the next model and the visitor only sees a short note. If a model says nothing for 12 seconds, the next one
is asked too and the first good answer wins (`AID_GATEWAY_RACE_AFTER`). Once a model has answered,
the rest of that question stays on it, because Gemini's thought signatures only work with the model that made them.

Only the service itself can call the gateway: requests from outside get 401, so nobody can use the keys.
**[See the real numbers](https://ask-indias-data.onrender.com/?switches)**: calls saved by a switch, failures, speed and who answered.
Every call is logged, and the raw totals are public at [`/api/stats`](https://ask-indias-data.onrender.com/api/stats)
under `gateway`: calls, calls saved by a switch, failures, speed and which models answered.
Set `AID_GATEWAY=off` to call the models directly.

## Run it locally

```bash
pip install -r requirements.txt
python scripts/download_data.py      # official files -> data/raw
python -m etl.build                  # builds data/aid.duckdb
python -m pytest -q                  # 231 tests
cd frontend && npm install && npm test && cd ..   # 11 tests of the 3D map
cp .env.example .env                 # add a free Gemini key (optional)
uvicorn app.api:app --reload --port 8000
cd frontend && npm install && npm run dev   # open http://localhost:5173
```

No key? The seven example questions still run live on the real data (demo mode).

**Benchmark the agent** (needs a key): `python -m evals.run_evals --split holdout`. A Markdown report is saved to `evals/results/`.
Compare models fairly (one model, no fallbacks): `python -m evals.run_evals --split holdout --model gemini-3.6-flash`, then `python -m evals.compare --save`.
See what went wrong: `python -m evals.show_fails`. Turn visitor thumbs down into new test questions: `python -m evals.from_feedback`.

**Docker:** `docker build -t aid . && docker run -p 8000:8000 --env-file .env aid`

**Deploy free on Render:** New → Blueprint → pick this repo (`render.yaml`), then add `AID_API_KEY` in Environment.

## Sources and licences
RBI Handbook of Statistics on Indian States · UDISE+, Ministry of Education · MoSPI *Children in India 2025* (NFHS-5) · Office of the Registrar General & Census Commissioner, India · National Crime Records Bureau. Used with acknowledgement for non-commercial, educational purposes.

---
Built by **Elijah Arasavilli**
