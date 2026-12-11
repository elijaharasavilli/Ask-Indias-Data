# India Data MCP server 1.0: your steps (about 30 minutes)

This zip adds the MCP server to **AID v4.2** (your current GitHub code). It only adds or changes the files
listed below, so nothing from v4.2 is lost. **All 178 tests pass** (104 old + 74 new MCP tests).

## What's new (short)

- **11 tools** (was 8): new `state_trend` (change over the years), `check_fact` (TRUE / FALSE verdicts),
  `about_server`. `compare_states` now has 19 metrics (was 13).
- **Interactive charts inside Claude** for rankings and trends: hover, table view, Copy CSV, switch metric.
- **State names in Hindi, Telugu, Tamil** and with typos ("తెలంగాణ", "Maharastra" both work).
- **Security fix:** the rate limit could be dodged with a fake IP header. Fixed in the MCP server AND in AID's
  `/api/ask` and `/api/feedback`.
- **One Render service** serves the website and `/mcp`: no extra free hours, your keep-awake action keeps both warm.
- **Usage numbers + logs:** `/api/mcp/stats`, one log line per tool call. Optional Sentry error reports.
- **One-click install** for Claude Desktop (`india-data.mcpb`, built by CI) and a `server.json` for the
  official MCP Registry.
- **Benchmark** now runs all 105 questions through MCP, with a score per category.

## 1. Copy the files into AID (2 min)

In **PowerShell** (change the path if AID is somewhere else):

```powershell
cd C:\Projects\Ask-Indias-Data
Expand-Archive "$HOME\Downloads\AID-MCP-v1.zip" -DestinationPath . -Force
git rm -r --quiet aid-evals-fix
git status
```

`git rm` removes the old stray `aid-evals-fix` folder (an old copy of one eval file, not used).
In `git status` you should see **only** these, and **no** `D` (deleted) lines except `aid-evals-fix`:

- changed: `.github/workflows/ci.yml`, `.gitignore`, `Dockerfile`, `README.md`, `app/api.py`, `app/usage.py`,
  `render.yaml`, `requirements.txt`
- new: `app/clientip.py`, `docs/MCP.md`, `evals/run_mcp_evals.py`, `mcp_server/`, `scripts/build_mcpb.py`,
  `server.json`, `tests/test_mcp_server.py`, `tests/test_mcp_v1.py`, `START-HERE-MCP.md`

## 2. Install and test (5 min)

```powershell
.venv\Scripts\activate
pip install -r requirements.txt
python -m pytest -q
python -m mcp_server --check
```

You should see **178 passed**, then a list of 11 tools and "All good." 📸 Send me a screenshot.

(Always `python -m pytest`, not plain `pytest`.)

## 3. Push (2 min)

```powershell
git add -A
git commit -m "India Data MCP server 1.0: 11 tools, trends, fact checks, interactive charts, /mcp on the same service, rate-limit fix, usage stats, .mcpb bundle"
git push
```

Check that **CI goes green** on GitHub. Render deploys by itself (about 5 minutes).

## 4. Check it's live (2 min)

Open these in your browser:

- https://ask-indias-data.onrender.com/api/health → `"ok": true` (the website still works)
- https://ask-indias-data.onrender.com/api/mcp/stats → `"tool_calls": 0` for now

## 5. Use it in claude.ai (5 min) ⭐ the best part

1. claude.ai → **Settings → Connectors → Add custom connector**
2. Name: `India Data` · URL: `https://ask-indias-data.onrender.com/mcp` → Add
3. In a new chat, turn on India Data (the tools button) and try:
   - **"Show the top 10 states by government hospital beds per lakh people"** → a bar chart. Change the
     metric in the chart's dropdown.
   - **"How did rice production change in Punjab and Telangana since 2010?"** → a line chart.
   - **"Fact-check: Andhra Pradesh produces more rice than Punjab"** → FALSE, with both official numbers.
   - **"తెలంగాణ గురించి చెప్పు"** → a Telangana profile.

📸 Screenshot each one. The charts are great for the LinkedIn post and the README.

## 6. Optional: one-click Claude Desktop (3 min)

GitHub → your repo → **Actions** → latest CI run → **Artifacts** → `india-data-mcpb` → download, unzip,
double-click `india-data.mcpb` → **Install**. If your Claude Desktop says it can't run it, use the manual
config in `docs/MCP.md` instead.

## 7. Optional: the MCP benchmark (uses your free Gemini key)

105 questions take a long time on the free tier, so run it in parts:

```powershell
$env:AID_API_KEY="your-gemini-key"
$env:AID_BACKUP_API_KEY="your-groq-key"
python -m evals.run_mcp_evals --limit 35
```

Send me the score from `evals\results\mcp_*.md`.

## 8. Optional: Sentry error reports

sentry.io → free account → new Python project → copy the DSN → Render → ask-indias-data → Environment →
`SENTRY_DSN` = that DSN → Save. Errors from the website and `/mcp` then show up in Sentry.

## 9. Later: list it in the official MCP Registry

After step 5 works, follow https://modelcontextprotocol.io/registry/quickstart to install `mcp-publisher`, then
in the AID folder: `mcp-publisher login github` and `mcp-publisher publish`. It uses `server.json`.

## If something goes wrong

- **Tests: "aid.duckdb not found"** → `python scripts/download_data.py` then `python -m etl.build`.
- **pip can't find duckdb 2 or mcp 2** → your venv must be Python 3.11 or newer (3.12 is best).
- **claude.ai says it can't connect** → open `/api/health` first (the site may be waking up), then try again.
- **Claude Desktop doesn't show india-data** → check `%APPDATA%\Claude\logs\mcp-server-india-data.log`
  and send me the last lines.

## What I tested here, and what I couldn't

Tested: all 178 tests; the server over the real MCP protocol (in memory, stdio and HTTP); the AID website with
`/mcp` running under uvicorn and a real MCP client connecting to it; the rate limit with fake IP headers; the
chart in a test host page (light and dark, hover, table, metric switch); the `.mcpb` bundle unpacked into an
empty folder and started with `uv` like Claude Desktop does; `manifest.json` and `server.json` against
their official schemas.

Not tested: claude.ai and Claude Desktop themselves, Render, the real Census 2011 file (my workspace
can't download it, so I used a stand-in; one census test failed only because of that), and the benchmark
with real Gemini.

Your repo has no LICENSE file yet. Your portfolio plan wants one. Tell me which licence you want and I'll add it.
