"""Safety and agent-loop tests. No API key needed: a scripted fake model plays the LLM."""
import json

import pytest

from app.agent import run_agent
from app.db import SafeDB, UnsafeQuery, validate
from app.demo import EXAMPLES, run_demo


@pytest.fixture(scope="module")
def db():
    return SafeDB()


# ---- SQL safety ------------------------------------------------------------
@pytest.mark.parametrize("sql", [
    "DROP TABLE states",
    "DELETE FROM states",
    "INSERT INTO states VALUES ('XX','x','x')",
    "SELECT 1; DROP TABLE states",
    "ATTACH 'other.db'",
    "COPY states TO 'out.csv'",
    "SET enable_external_access = true",
    "",
])
def test_rejects_non_select(sql):
    with pytest.raises(UnsafeQuery):
        validate(sql)


def test_cannot_read_files(db):
    import duckdb
    with pytest.raises(duckdb.PermissionException):
        db.query("SELECT * FROM read_csv('/etc/passwd')")


def test_row_limit(db):
    r = db.query("SELECT * FROM range(1000)", max_rows=50)
    assert len(r.rows) == 50 and r.truncated


def test_timeout(db):
    with pytest.raises(TimeoutError):
        db.query("SELECT count(*) FROM range(10000000000) a", timeout=0.3)


def test_still_works_after_timeout(db):
    assert db.query("SELECT 1 AS x").rows == [[1]]


# ---- agent loop with a fake model -------------------------------------------
class FakeModel:
    """Plays back scripted tool calls, and records what the agent sent back."""

    def __init__(self, script):
        self.script = list(script)
        self.seen = []

    def chat(self, messages, tools):
        self.seen.append(messages[-1])
        name, args = self.script.pop(0)
        return {"content": None, "tool_calls": [{"id": f"c{len(self.seen)}", "name": name, "arguments": json.dumps(args)}]}


def test_agent_happy_path(db):
    sql = "SELECT s.state_name AS state, r.production_thousand_tonnes AS t FROM rice_production r JOIN states s USING (state_id) WHERE crop_year='2024-25' ORDER BY t DESC LIMIT 3"
    m = FakeModel([
        ("run_sql", {"sql": sql, "purpose": "top producers"}),
        ("final_answer", {"answer": "Uttar Pradesh leads.", "sql": sql,
                          "chart": {"type": "bar", "x": "state", "y": ["t"]}, "sources": ["rice_production"]}),
    ])
    events = list(run_agent("top rice states?", db, m))
    final = events[-1]
    assert final["type"] == "answer"
    assert final["table"]["rows"][0][0] == "Uttar Pradesh"   # re-run by the server, not copied from the model
    assert final["chart"]["type"] == "bar"
    assert final["sources"][0]["organisation"].startswith("RBI")


def test_agent_self_corrects_sql_error(db):
    m = FakeModel([
        ("run_sql", {"sql": "SELECT nope FROM states", "purpose": "typo"}),
        ("run_sql", {"sql": "SELECT count(*) AS n FROM states", "purpose": "fixed"}),
        ("final_answer", {"answer": "36", "sql": "SELECT count(*) AS n FROM states",
                          "chart": {"type": "none"}, "sources": []}),
    ])
    events = list(run_agent("how many states?", db, m))
    assert any(e["type"] == "sql_error" for e in events)
    assert "ERROR" in m.seen[1]["content"]          # the error was fed back to the model
    assert events[-1]["table"]["rows"] == [[36]]


def test_agent_blocks_writes(db):
    m = FakeModel([
        ("run_sql", {"sql": "DROP TABLE states", "purpose": "evil"}),
        ("final_answer", {"answer": "ok", "sql": "SELECT 1 AS x", "chart": {"type": "none"}, "sources": []}),
    ])
    list(run_agent("drop it", db, m))
    assert "REJECTED" in m.seen[1]["content"]
    assert db.query("SELECT count(*) FROM states").rows == [[36]]


def test_chart_with_wrong_columns_is_not_drawn(db):
    m = FakeModel([("final_answer", {"answer": "x", "sql": "SELECT 1 AS a", "sources": [],
                                     "chart": {"type": "bar", "x": "made_up", "y": ["a"]}})])
    assert list(run_agent("q", db, m))[-1]["chart"]["type"] == "none"


@pytest.mark.parametrize("ex", EXAMPLES, ids=[e["id"] for e in EXAMPLES])
def test_demo_examples_run(db, ex):
    final = list(run_demo(ex, db))[-1]
    assert final["type"] == "answer" and final["table"]["rows"] and final["answer"]
    assert final["chart"]["type"] == ex["chart"]["type"]   # chart columns exist in the result


def test_follow_up_history_is_sent(db):
    m = FakeModel([("final_answer", {"answer": "ok", "sql": "SELECT 1 AS x", "chart": {"type": "none"}, "sources": []})])
    hist = [{"question": "Top rice state 2024-25?", "answer": "Uttar Pradesh.", "sql": "SELECT 1"}]
    captured = {}
    orig = m.chat
    def spy(messages, tools):
        captured["m"] = messages
        return orig(messages, tools)
    m.chat = spy
    list(run_agent("and in 2023-24?", db, m, hist))
    roles = [x["role"] for x in captured["m"]]
    assert roles[:4] == ["system", "user", "assistant", "user"]
    assert "Uttar Pradesh" in captured["m"][2]["content"] and captured["m"][3]["content"] == "and in 2023-24?"


def test_agent_rag_definition(db):
    m = FakeModel([
        ("search_docs", {"query": "pupil teacher ratio meaning"}),
        ("final_answer", {"answer": "PTR is students per teacher.", "sql": "", "chart": {"type": "none"},
                          "sources": [], "docs": ["Pupil-teacher ratio (PTR)", "Made-up title"]}),
    ])
    events = list(run_agent("What does PTR mean?", db, m))
    docs = [e for e in events if e["type"] == "docs"][0]
    assert docs["titles"][0] == "Pupil-teacher ratio (PTR)"
    assert "students per teacher" in m.seen[1]["content"]          # passage text was given to the model
    final = events[-1]
    assert final["table"] == {"columns": [], "rows": []}            # no SQL needed, no error
    assert final["references"] == [{"title": "Pupil-teacher ratio (PTR)", "source": "UDISE+, Ministry of Education."}]


def test_parallel_queries_from_many_threads(db):
    """FastAPI runs requests in a thread pool: the database must handle parallel use."""
    from concurrent.futures import ThreadPoolExecutor
    sql = "SELECT count(*) FROM rice_production r JOIN states s USING (state_id)"
    def work(i):
        db.tables()
        db.columns("states")
        return db.query(sql).rows[0][0]
    with ThreadPoolExecutor(16) as ex:
        results = list(ex.map(work, range(200)))
    assert set(results) == {645}


def test_timeout_only_stops_its_own_query(db):
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(2) as ex:
        slow = ex.submit(db.query, "SELECT count(*) FROM range(10000000000) a", 200, 0.5)
        fast = ex.submit(db.query, "SELECT 42 AS x")
        assert fast.result().rows == [[42]]
        with pytest.raises(TimeoutError):
            slow.result()


def test_agent_is_told_to_answer_before_running_out_of_steps(db):
    from app.agent import MAX_STEPS
    sql = {"sql": "SELECT 1 AS x", "purpose": "explore"}
    m = FakeModel([("run_sql", sql)] * (MAX_STEPS - 1) +
                  [("final_answer", {"answer": "done", "sql": "SELECT 1 AS x", "chart": {"type": "none"}, "sources": []})])
    captured = []
    orig = m.chat
    def spy(messages, tools):
        captured.append([x.get("content") for x in messages if x["role"] == "user"])
        return orig(messages, tools)
    m.chat = spy
    events = list(run_agent("keep exploring", db, m))
    assert events[-1]["type"] == "answer"
    assert any("Call final_answer now" in (c or "") for c in captured[-1])
