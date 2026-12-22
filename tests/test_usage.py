"""Usage log and thumbs up/down (no AI key needed: uses a reviewed example question)."""
import json

import pytest
from fastapi.testclient import TestClient

import app.api as api
from app.usage import UsageLog

client = TestClient(api.app)
EXAMPLE = "Which 5 states produced the most rice in 2024-25?"


@pytest.fixture(autouse=True)
def fresh_log(tmp_path, monkeypatch):
    log = UsageLog(url="", sqlite_path=tmp_path / "usage.sqlite")
    monkeypatch.setattr(api, "usage", log)
    api._hits.clear()
    return log


def answer_of(question):
    r = client.post("/api/ask", json={"question": question})
    return [json.loads(line[6:]) for line in r.text.splitlines() if line.startswith("data: ")][-1]


def test_every_question_is_logged_and_answer_has_qid(fresh_log):
    ans = answer_of(EXAMPLE)
    assert ans["type"] == "answer" and len(ans["qid"]) == 32
    s = client.get("/api/stats").json()
    assert s["questions"] == 1 and s["answered"] == 1 and s["storage"] == "sqlite"


def test_failed_question_is_logged_as_not_ok(monkeypatch):
    monkeypatch.delenv("AID_API_KEY", raising=False)
    assert answer_of("Something not in the examples")["type"] == "error"
    s = client.get("/api/stats").json()
    assert s["questions"] == 1 and s["answered"] == 0


def test_thumbs_up_and_down(fresh_log):
    qid = answer_of(EXAMPLE)["qid"]
    assert client.post("/api/feedback", json={"qid": qid, "vote": "down", "note": "wrong year"}).json()["ok"]
    assert client.get("/api/stats").json()["thumbs_down"] == 1
    # voting again replaces the old vote
    client.post("/api/feedback", json={"qid": qid, "vote": "up"})
    s = client.get("/api/stats").json()
    assert s["thumbs_up"] == 1 and s["thumbs_down"] == 0


def test_feedback_is_checked():
    assert client.post("/api/feedback", json={"qid": "a" * 32, "vote": "up"}).status_code == 404
    qid = answer_of(EXAMPLE)["qid"]
    assert client.post("/api/feedback", json={"qid": qid, "vote": "maybe"}).status_code == 422
    assert client.post("/api/feedback", json={"qid": qid, "vote": "up", "note": "x" * 301}).status_code == 422


def test_stats_never_show_question_text():
    answer_of(EXAMPLE)
    assert "rice" not in json.dumps(client.get("/api/stats").json()).lower()


def test_broken_log_never_breaks_answers(monkeypatch, tmp_path):
    bad = UsageLog(url="postgresql://nobody@127.0.0.1:1/none")  # can't connect: logging turns itself off
    assert not bad.ready
    monkeypatch.setattr(api, "usage", bad)
    assert answer_of(EXAMPLE)["type"] == "answer"
    assert client.get("/api/stats").json()["questions"] == 0


def test_thumbs_down_list_for_new_eval_questions(fresh_log):
    qid = answer_of(EXAMPLE)["qid"]
    client.post("/api/feedback", json={"qid": qid, "vote": "down", "note": "missing Odisha"})
    rows = fresh_log.thumbs_down()
    assert rows[0][0] == EXAMPLE and rows[0][1] == "missing Odisha"


def test_rate_limiter_forgets_quiet_visitors(monkeypatch):
    from app import api as a

    a._hits.clear()
    monkeypatch.setattr(a, "MAX_TRACKED_IPS", 3)
    clock = [1000.0]
    monkeypatch.setattr(a.time, "time", lambda: clock[0])
    for i in range(4):
        a.rate_limited(f"10.0.0.{i}")
    clock[0] += 120  # a quiet two minutes later, a new visitor arrives
    assert a.rate_limited("10.0.0.99") is False
    assert list(a._hits) == ["10.0.0.99"]
    a._hits.clear()
