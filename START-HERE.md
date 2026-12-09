# START HERE (Windows, about 20 minutes)

You need **Python 3.12+**, **Node.js 20+** and **Git**. Check in PowerShell:
```powershell
python --version
node --version
git --version
```

## 1. Unzip and install (5 min)
Unzip `AID-v3.zip` into a folder, for example `C:\Projects\aid`, then in PowerShell:
```powershell
cd C:\Projects\aid
python -m venv .venv
.\.venv\Scripts\Activate.ps1        # if blocked: Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
pip install -r requirements.txt
python -m etl.build                 # builds data\aid.duckdb from data\raw
python -m pytest -q                 # should say: 90 passed
```

## 2. Add your free AI key (2 min)
1. Open https://aistudio.google.com/apikey and click **Create API key**.
2. Copy `.env.example` to a new file named `.env` in the same folder.
3. Paste your key after `AID_API_KEY=` in `.env` and save.

**Never paste the key in a chat, a screenshot or GitHub.** `.env` is already in `.gitignore`.

Load it into this PowerShell window:
```powershell
Get-Content .env | ForEach-Object { if ($_ -match '^\s*([^#=]+)=(.*)$') { [Environment]::SetEnvironmentVariable($matches[1].Trim(), $matches[2].Trim()) } }
```

## 3. Run it (3 min)
Window 1 (backend):
```powershell
uvicorn app.api:app --reload --port 8000
```
Window 2 (website):
```powershell
cd C:\Projects\aid\frontend
npm install
npm run dev
```
Open http://localhost:5173. The pill at the top right should say **AI online**. Try a free question like
"Which state had the highest literacy in 2011?" and a follow-up like "and the lowest?".

## 4. Get your accuracy score (5 min)
In Window 1, stop the server (Ctrl+C), then:
```powershell
python -m evals.run_evals
```
It prints a score like `Score: 29/33 = 88%` and saves a report in `evals\results\`.
Send me the report (not the key), and we'll fix the failures together and re-run.

## 5. Put it on GitHub (5 min)
Create a new **public** repo named `Ask-Indias-Data` on github.com (no README), then:
```powershell
cd C:\Projects\aid
git init
git add .
git status          # make sure .env and data\aid.duckdb are NOT in the list
git commit -m "AID: Ask India's Data, AI data analyst for official Indian statistics"
git branch -M main
git remote add origin https://github.com/elijaharasavilli/Ask-Indias-Data.git
git push -u origin main
```
GitHub Actions will run all tests automatically (the green CI badge in the README).

## 6. Deploy free (optional, 10 min)
On https://render.com: **New → Blueprint →** pick `Ask-Indias-Data`. Add `AID_API_KEY` under **Environment**.
The free plan sleeps when unused, so the first visit takes about 30 seconds to wake up.
