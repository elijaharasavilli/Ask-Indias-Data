"""Usage log: every question asked on the site, how it went, and thumbs up/down feedback.

Where it is stored:
- AID_USAGE_DB_URL set (a Postgres URL, e.g. a free Neon database): kept there, so it survives
  Render restarts. Use this in production.
- not set: a local SQLite file, data/usage.sqlite. Fine on a laptop. On Render free it is wiped
  whenever the service sleeps or redeploys.

Logging must never break answering: every method catches its own errors and returns quietly.
Only aggregate numbers are ever shown publicly (/api/stats); question text stays private.
"""
from __future__ import annotations

import logging
import os
import sqlite3
import threading
import time
from pathlib import Path

log = logging.getLogger("aid.usage")
DEFAULT_SQLITE = Path(__file__).resolve().parent.parent / "data" / "usage.sqlite"

SCHEMA = [
    """CREATE TABLE IF NOT EXISTS questions (
        qid TEXT PRIMARY KEY, asked_at DOUBLE PRECISION NOT NULL, question TEXT NOT NULL,
        mode TEXT NOT NULL, ok INTEGER NOT NULL, error TEXT, seconds DOUBLE PRECISION,
        sql_calls INTEGER, model TEXT, follow_up INTEGER NOT NULL DEFAULT 0)""",
    """CREATE TABLE IF NOT EXISTS feedback (
        qid TEXT PRIMARY KEY, vote TEXT NOT NULL, note TEXT, given_at DOUBLE PRECISION NOT NULL)""",
]


class UsageLog:
    def __init__(self, url: str | None = None, sqlite_path: Path | None = None):
        self.url = url if url is not None else os.environ.get("AID_USAGE_DB_URL", "")
        self.sqlite_path = Path(sqlite_path or os.environ.get("AID_USAGE_SQLITE", DEFAULT_SQLITE))
        self.pg = self.url.startswith(("postgres://", "postgresql://"))
        self._lock = threading.Lock()
        self.ready = False
        try:
            with self._conn() as c:
                for s in SCHEMA:
                    c.execute(s)
            self.ready = True
        except Exception as e:  # noqa: BLE001
            log.warning("usage log disabled: %s", e)

    # one short connection per call: simple, thread safe, and fine at demo traffic
    def _conn(self):
        if self.pg:
            import psycopg  # only needed when a Postgres URL is set

            return psycopg.connect(self.url, connect_timeout=5, autocommit=True)
        self.sqlite_path.parent.mkdir(parents=True, exist_ok=True)
        c = sqlite3.connect(self.sqlite_path, timeout=5, isolation_level=None)
        return _SqliteCtx(c)

    def _sql(self, s: str) -> str:
        return s.replace("?", "%s") if self.pg else s

    def _run(self, sql: str, args: tuple = (), fetch: bool = False):
        if not self.ready:
            return [] if fetch else None
        try:
            with self._lock, self._conn() as c:
                cur = c.execute(self._sql(sql), args)
                return cur.fetchall() if fetch else None
        except Exception as e:  # noqa: BLE001
            log.warning("usage log error: %s", e)
            return [] if fetch else None

    def log_question(self, qid: str, question: str, mode: str, ok: bool, error: str = "",
                     seconds: float | None = None, sql_calls: int = 0, model: str = "", follow_up: bool = False):
        self._run("INSERT INTO questions (qid, asked_at, question, mode, ok, error, seconds, sql_calls, model, follow_up) "
                  "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                  (qid, time.time(), question[:500], mode, int(ok), error[:300], seconds, sql_calls, model[:80], int(follow_up)))

    def known(self, qid: str) -> bool:
        return bool(self._run("SELECT 1 FROM questions WHERE qid = ?", (qid,), fetch=True))

    def give_feedback(self, qid: str, vote: str, note: str = ""):
        # one vote per answer; voting again replaces it
        self._run("DELETE FROM feedback WHERE qid = ?", (qid,))
        self._run("INSERT INTO feedback (qid, vote, note, given_at) VALUES (?, ?, ?, ?)", (qid, vote, note[:300], time.time()))

    def stats(self, days: int = 30) -> dict:
        since = time.time() - days * 86400
        rows = self._run("SELECT mode, ok, seconds FROM questions WHERE asked_at >= ?", (since,), fetch=True)
        votes = self._run("SELECT vote, count(*) FROM feedback WHERE given_at >= ? GROUP BY vote", (since,), fetch=True)
        ai = sorted(s for m, ok, s in rows if m == "ai" and ok and s is not None)
        pct = lambda p: round(ai[min(len(ai) - 1, int(len(ai) * p))], 1) if ai else None  # noqa: E731
        v = dict(votes)
        return {
            "days": days, "questions": len(rows), "answered": sum(1 for _, ok, _ in rows if ok),
            "ai_answers": len(ai), "median_seconds": pct(0.5), "p95_seconds": pct(0.95),
            "thumbs_up": v.get("up", 0), "thumbs_down": v.get("down", 0), "storage": "postgres" if self.pg else "sqlite",
        }

    def thumbs_down(self, limit: int = 200) -> list[tuple]:
        return self._run("SELECT q.question, f.note, q.mode, q.model, q.error, f.given_at FROM feedback f "
                         "JOIN questions q USING (qid) WHERE f.vote = 'down' ORDER BY f.given_at DESC LIMIT ?",
                         (limit,), fetch=True)


class _SqliteCtx:
    """sqlite3 connections don't close on `with`; this one does."""

    def __init__(self, c: sqlite3.Connection):
        self.c = c

    def __enter__(self):
        return self.c

    def __exit__(self, *exc):
        self.c.close()
