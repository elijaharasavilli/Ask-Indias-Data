"""Turn thumbs-down answers into new test questions.

    python -m evals.from_feedback

Reads the usage log (AID_USAGE_DB_URL, or the local data/usage.sqlite) and writes
evals/review-feedback.md: every question a visitor marked as wrong, with their note.
For each real mistake, write the correct golden SQL by hand and add it to questions.yaml
with split: holdout. Never add the agent's own SQL as the golden answer.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

from app.usage import UsageLog


def main():
    log = UsageLog()
    rows = log.thumbs_down()
    out = Path(__file__).resolve().parent / "review-feedback.md"
    lines = [f"# Thumbs down to review ({len(rows)})", "", f"Storage: {log.stats()['storage']}", ""]
    for question, note, mode, model, error, at in rows:
        when = datetime.fromtimestamp(at).strftime("%Y-%m-%d %H:%M")
        lines += [f"## {question}", f"- when: {when} · mode: {mode} · model: {model or '-'}",
                  f"- visitor note: {note or '(none)'}", f"- error: {error or '-'}", "- [ ] real mistake? golden SQL:", ""]
    out.write_text("\n".join(lines), encoding="utf-8")
    print(f"{len(rows)} thumbs down. Saved {out.name}")


if __name__ == "__main__":
    main()
