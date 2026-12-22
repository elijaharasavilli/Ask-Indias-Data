"""Safe, read-only SQL execution for the agent.

Four layers of protection, so a bad or malicious query can never change data,
read files, or hang the server:
  1. The database is opened READ ONLY.
  2. External access (files, URLs) is switched off and the setting is locked.
  3. Only a single SELECT statement is accepted (checked with DuckDB's own parser).
  4. Results are capped in rows and the query is interrupted after a time limit.
"""
from __future__ import annotations

import os
import threading
from dataclasses import dataclass, field
from pathlib import Path

import duckdb

DB_PATH = Path(os.environ.get("AID_DB", Path(__file__).resolve().parent.parent / "data" / "aid.duckdb"))
MAX_ROWS = 200
TIMEOUT_S = 5.0


class UnsafeQuery(ValueError):
    """The query is not a single read-only SELECT."""


@dataclass
class QueryResult:
    columns: list[str]
    rows: list[list]
    truncated: bool = False
    sql: str = ""
    meta: dict = field(default_factory=dict)

    def preview(self, n: int = 30) -> str:
        """Compact text table the LLM can read."""
        head = " | ".join(self.columns)
        body = "\n".join(" | ".join(_fmt(v) for v in r) for r in self.rows[:n])
        more = f"\n... ({len(self.rows) - n} more rows)" if len(self.rows) > n else ""
        cut = "\n(result truncated at the row limit)" if self.truncated else ""
        return f"{head}\n{body}{more}{cut}" if self.rows else f"{head}\n(no rows)"


def _fmt(v) -> str:
    if isinstance(v, float):
        return f"{v:.4g}" if abs(v) < 1e6 else f"{v:,.0f}"
    return str(v)


def _clean(v):
    """JSON-safe values (DuckDB can return Decimal / big ints)."""
    if v is None or isinstance(v, (str, bool, int, float)):
        return v
    try:
        return float(v)
    except (TypeError, ValueError):
        return str(v)


def validate(sql: str) -> str:
    sql = sql.strip().rstrip(";").strip()
    if not sql:
        raise UnsafeQuery("Empty query.")
    try:
        stmts = duckdb.extract_statements(sql)
    except duckdb.Error as e:
        raise UnsafeQuery(f"SQL syntax error: {e}") from e
    if len(stmts) != 1:
        raise UnsafeQuery("Only one statement is allowed.")
    if stmts[0].type != duckdb.StatementType.SELECT:
        raise UnsafeQuery(f"Only SELECT queries are allowed (got {stmts[0].type.name}).")
    return sql


class SafeDB:
    def __init__(self, path: Path | str = DB_PATH):
        if not Path(path).exists():
            raise FileNotFoundError(f"{path} not found. Run: python -m etl.build")
        # Settings are passed at connect time so every connection to this file shares them.
        self.con = duckdb.connect(str(path), read_only=True,
                                  config={"enable_external_access": False, "lock_configuration": True})

    def _cursor(self) -> duckdb.DuckDBPyConnection:
        """A fresh cursor per call. DuckDB cursors are cheap, share the same read-only database,
        and can run in parallel threads (FastAPI serves requests from a thread pool)."""
        return self.con.cursor()

    def query(self, sql: str, max_rows: int = MAX_ROWS, timeout: float = TIMEOUT_S,
              params: list | None = None) -> QueryResult:
        """Run one checked SELECT. Values go in `params` (? placeholders), never into the SQL text."""
        sql = validate(sql)
        # The SQL itself must be text here: this is the text-to-SQL path. validate() allowed exactly one
        # SELECT, and the connection is read-only with no file or network access.
        wrapped = f"SELECT * FROM ({sql}) AS q LIMIT ?"  # noqa: S608
        cur = self._cursor()
        timer = threading.Timer(timeout, cur.interrupt)  # stops only this query
        timer.start()
        try:
            cur.execute(wrapped, [*(params or []), max_rows + 1])
            rows = cur.fetchall()
            cols = [d[0] for d in cur.description]
        except duckdb.InterruptException as e:
            raise TimeoutError(f"Query took longer than {timeout:.0f}s and was stopped.") from e
        finally:
            timer.cancel()
            cur.close()
        truncated = len(rows) > max_rows
        rows = [[_clean(v) for v in r] for r in rows[:max_rows]]
        return QueryResult(cols, rows, truncated, sql)

    def tables(self) -> list[str]:
        with self._cursor() as cur:
            return [r[0] for r in cur.execute(
                "SELECT table_name FROM information_schema.tables WHERE table_schema='main' ORDER BY 1").fetchall()]

    def table_ref(self, name: str) -> str:
        """A table name, quoted, ready to put in SQL. Only names that exist in this database pass,
        because table names can't be sent as ? parameters."""
        if name not in self.tables():
            raise UnsafeQuery(f"Unknown table: {name}")
        return '"' + name.replace('"', '""') + '"'

    def count(self, table: str) -> int:
        return self.query(f"SELECT count(*) FROM {self.table_ref(table)}").rows[0][0]  # noqa: S608 - checked name

    def sample(self, table: str, n: int) -> QueryResult:
        """The first n rows of a table (the row limit is applied by query(), not written into the SQL)."""
        return self.query(f"SELECT * FROM {self.table_ref(table)}", max_rows=n)  # noqa: S608 - checked name

    def columns(self, table: str) -> list[tuple[str, str]]:
        with self._cursor() as cur:
            return cur.execute(
                "SELECT column_name, data_type FROM information_schema.columns WHERE table_name=? ORDER BY ordinal_position",
                [table]).fetchall()
