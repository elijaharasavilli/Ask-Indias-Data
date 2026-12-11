# India Data MCP server 1.1: your steps (about 15 minutes)

Your AID folder: **`C:\Projects\aid`**. The zip goes into your Downloads folder.
**All 198 tests pass** (104 AID + 94 MCP).

## What's new in 1.1

1. **Charts appear much more often.** Claude used to answer some questions with plain SQL and text. Now the tools
   tell Claude clearly which one to use, and even `run_sql` draws its own chart (years → line, states → bar).
2. **India map:** a Map button on every ranking (one square per state, coloured by the number).
3. **State card:** "tell me about Telangana" shows every number with its rank (#2 of 31) and ▲▼ vs India.
4. **Fact-check card:** a big TRUE / FALSE badge, the claim, and the two numbers side by side.
5. **India line:** rankings and the students-per-teacher trend show the India figure (or the median state).
6. **Per lakh people:** a button switches totals to fair per-person numbers (rice kg per person, schools per lakh...).
7. **New tool `relate_metrics`:** "is literacy related to hospital beds?" → scatter chart + correlation, with a
   reminder that correlation is not causation.

Also: charts fit a phone screen, and this guide now uses `C:\Projects\aid`.

## 1. Unzip into AID (1 min)

In **PowerShell**:

```powershell
cd C:\Projects\aid
Expand-Archive "$HOME\Downloads\AID-MCP-v1.1.zip" -DestinationPath . -Force
git status
```

You should see only `M` (changed) lines and 2 new files (`mcp_server/charts.py`, `tests/test_mcp_v11.py`).
**No `D` lines.**

## 2. Test (3 min)

```powershell
.venv\Scripts\activate
python -m pytest -q
python -m mcp_server --check
```

You should see **198 passed**, then **"India Data MCP server 1.1.0: 12 tools"** and **"All good."**
(No `pip install` needed this time: no new packages.)

## 3. Push (1 min)

```powershell
git add -A
git commit -m "India Data MCP server 1.1: charts more often, India map, state and fact-check cards, India line, per-person metrics, relate_metrics"
git push
```

Wait about 5 minutes for Render. Check https://ask-indias-data.onrender.com/api/health shows `"ok": true`.

## 4. Refresh the connector in Claude (1 min)

claude.ai → Settings → Connectors → **India Data (AID)** → disconnect and connect again (or remove it and add
`https://ask-indias-data.onrender.com/mcp` again). This makes Claude load the new tool list.

## 5. Try it (5 min) 📸 screenshot each one

Open a **new chat** for each:

1. `Top 10 states by rice production` → bar chart with the median line → click **Map** → click **Per lakh people**
2. `How did rice production change in Punjab and Telangana since 2010?` → line chart
3. `Fact-check: Andhra Pradesh produces more rice than Punjab` → **FALSE** card
4. `తెలంగాణ గురించి చెప్పు` → Telangana state card
5. `Is literacy related to government hospital beds across states?` → scatter chart

These are your Monday LinkedIn pictures.

## If something goes wrong

- **Tests fail** → send me a screenshot of the red part.
- **Claude still shows the old tools** → step 4 again, then a new chat.
- **A question still comes as text** → say "show it as a chart" or "use compare_states", and send me a screenshot
  of the tools list ("Used India Data ... ›") so I can tune it.
