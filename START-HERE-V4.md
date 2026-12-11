# AID v4: everything in one update

This one zip replaces the three small zips from today. It has all of them plus the new features.

## What's inside
1. **Benchmark: 105 questions** (33 dev + 72 holdout the agent was never tuned on), with Hindi and Telugu questions.
2. **Honest test runner:** AI errors show as ERROR and never count as a pass. The run stops after 3 errors in a row and tells you how to continue (`--start-from`).
3. **Comparison questions fixed:** "Compare A and B" now accepts A and B in any order. Rankings are still strict.
4. **Model comparison:** `--model` tests one model with no fallbacks. `python -m evals.compare --save` makes a table.
5. **show_fails:** shows what the agent actually said on each failed question.
6. **Usage log (new):** every question on the site is saved (no names) with speed, errors and model.
7. **Thumbs up / thumbs down (new):** under every answer. A thumbs down asks what was wrong.
8. **/api/stats (new):** public numbers (questions, answer rate, median and p95 speed, thumbs). Never shows question text.
9. **from_feedback (new):** turns thumbs down into a review list, so real mistakes become new test questions.
10. README updated (105 questions, 103 tests, new commands).

## 1. Copy the files in (2 min)
In PowerShell:
```powershell
cd C:\Projects\aid
git pull
Expand-Archive "$HOME\Downloads\AID-v4.zip" -DestinationPath "$HOME\Downloads\aid-v4" -Force
Copy-Item "$HOME\Downloads\aid-v4\AID-v4\*" . -Recurse -Force
Copy-Item "$HOME\Downloads\aid-v4\AID-v4\.gitignore" . -Force
Remove-Item .\START-HERE-V4.md
```

## 2. Install and test (3 min)
```powershell
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m pytest -q                       # should say: 103 passed
```

## 3. Finish the benchmark (5 min, needs your key)
Load your key, then rerun only the 4 questions that need it:
```powershell
Get-Content .env | ForEach-Object { if ($_ -match '^\s*([^#=]+)=(.*)$') { [Environment]::SetEnvironmentVariable($matches[1].Trim(), $matches[2].Trim()) } }
python -m evals.run_evals --only h-rice-ap-vs-tg-2024
python -m evals.run_evals --only h-rain-up-east-west
python -m evals.run_evals --only h-health-up-rural-share
python -m evals.run_evals --only h-trap-private-schools
python -m evals.show_fails
```
Send Claude a photo of the results.

## 4. Try thumbs up/down on your laptop (optional, 3 min)
Start the site like before (uvicorn + npm run dev), ask a question, click 👍 or 👎.
Then open http://localhost:8000/api/stats and you'll see the count go up.

## 5. Keep the log safe on Render (5 min, free)
On Render free the disk is wiped when the site sleeps, so use a free Postgres database:
1. Go to neon.tech (you already have an account from CampusBot). Create a new project named **aid-usage**.
2. Copy the connection string (starts with `postgresql://`).
3. Render dashboard → ask-indias-data → Environment → Add `AID_USAGE_DB_URL` = that string → Save.
4. After it redeploys, open https://ask-indias-data.onrender.com/api/stats. It should say `"storage": "postgres"`.

Never paste the connection string in a chat, a screenshot or GitHub.

## 6. Push
```powershell
git add .
git status          # check that .env and data\usage.sqlite are NOT listed
git commit -m "AID v4: 105 question benchmark with holdout, usage log, thumbs feedback, stats"
git push
```
Render redeploys by itself after the push.
