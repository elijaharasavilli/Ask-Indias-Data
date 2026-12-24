"""Answer cache + live 'waiting for the rate limit' notices."""
import json
import time

from fastapi.testclient import TestClient

import app.api as api
from app.agent import run_agent
from app.cache import AnswerCache, normalize
from app.db import SafeDB

FINAL = {"answer": "Kerala, 94%.", "sql": "SELECT 'Kerala' AS state, 94.0 AS pct",
         "chart": {"type": "none"}, "sources": ["census_2011"]}


class SlowRateLimitedModel:
    """Like the real client after a 429: records a notice, waits, then answers."""

    def __init__(self):
        self.notices = []
        self.calls = 0

    def chat(self, messages, tools):
        self.calls += 1
        self.notices.append({"seconds": 1, "reason": "Free AI tier is busy (rate limit)"})
        time.sleep(0.6)
        return {"content": None, "tool_calls": [{"id": "c1", "name": "final_answer", "arguments": json.dumps(FINAL)}]}


def test_wait_notice_is_streamed_before_the_answer():
    events = list(run_agent("literacy?", SafeDB(), SlowRateLimitedModel()))
    kinds = [e["type"] for e in events]
    assert "wait" in kinds and kinds.index("wait") < kinds.index("answer")
    w = next(e for e in events if e["type"] == "wait")
    assert w["seconds"] == 1 and "rate limit" in w["reason"]


def test_model_error_inside_thread_is_reported():
    class Broken:
        notices: list = []
        def chat(self, m, t):
            err = RuntimeError("boom")
            err.status_code = 429
            raise err
    ev = list(run_agent("q", SafeDB(), Broken()))[-1]
    assert ev["type"] == "error" and "free AI tier" in ev["message"]


def test_normalize():
    assert normalize("  Which STATE had  the highest literacy in 2011? ") == "which state had the highest literacy in 2011"


def test_cache_lru_and_only_successes():
    c = AnswerCache(max_items=2)
    list(c.record("a", [{"type": "answer", "answer": "x", "table": {"rows": []}}]))
    list(c.record("b", [{"type": "answer", "answer": "y", "table": {"error": "bad sql"}}]))  # not cached
    list(c.record("c", [{"type": "answer", "answer": "z", "table": {"rows": []}}]))
    list(c.record("d", [{"type": "answer", "answer": "w", "table": {"rows": []}}]))
    assert c.get("a") is None and c.get("b") is None and c.get("d")["answer"] == "w"


def test_api_second_ask_is_instant_and_uses_no_ai(monkeypatch):
    model = SlowRateLimitedModel()
    monkeypatch.setenv("AID_API_KEY", "test")
    monkeypatch.setattr(api.gateway, "make_llm", lambda usage=None: model)
    monkeypatch.setattr(api, "cache", AnswerCache())
    client = TestClient(api.app)
    q = {"question": "Which state had the highest literacy in 2011?"}
    first = [json.loads(line[6:]) for line in client.post("/api/ask", json=q).text.splitlines() if line.startswith("data: ")]
    assert first[-1]["type"] == "answer" and model.calls == 1
    t0 = time.time()
    second = [json.loads(line[6:]) for line in client.post("/api/ask", json={"question": "which state had the highest literacy in 2011"}).text.splitlines() if line.startswith("data: ")]
    assert second[-1]["cached"] is True and second[-1]["answer"] == "Kerala, 94%."
    assert model.calls == 1 and time.time() - t0 < 0.5
    # follow-ups are never served from the cache
    fu = {"question": "Which state had the highest literacy in 2011?", "history": [{"question": "x", "answer": "y"}]}
    client.post("/api/ask", json=fu)
    assert model.calls == 2
