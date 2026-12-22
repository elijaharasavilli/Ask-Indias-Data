"""API tests (no AI key needed)."""
import json

from fastapi.testclient import TestClient

from app.api import app

client = TestClient(app)


def events(resp):
    return [json.loads(line[6:]) for line in resp.text.splitlines() if line.startswith("data: ")]


def test_health():
    assert client.get("/api/health").json()["ok"] is True


def test_examples_and_tables():
    assert len(client.get("/api/examples").json()) == 7
    names = {t["table"] for t in client.get("/api/tables").json()}
    assert {"rice_production", "census_2011", "rainfall_state"} <= names


def test_ask_example_streams_answer():
    r = client.post("/api/ask", json={"question": "Which 5 states produced the most rice in 2024-25?"})
    ev = events(r)
    assert ev[0]["type"] == "step" and ev[-1]["type"] == "answer"
    assert ev[-1]["table"]["rows"][0][0] == "Uttar Pradesh"


def test_free_question_without_key(monkeypatch):
    monkeypatch.delenv("AID_API_KEY", raising=False)
    ev = events(client.post("/api/ask", json={"question": "Something not in the examples"}))
    assert ev[-1]["type"] == "error"


def test_validation():
    assert client.post("/api/ask", json={"question": "x"}).status_code == 422


def test_insights_are_real_numbers():
    d = client.get("/api/insights").json()
    assert len(d["facts"]) == 7 and d["facts"][0]["value"] == "20.8 Mt"
    ids = {e["id"] for e in client.get("/api/examples").json()}
    assert all(f["ask"] in ids for f in d["facts"])
    assert len(d["spark"]["values"]) == 21


def test_home_page_towers_are_the_official_rice_numbers():
    """The 3D map on the home page: million tonnes per state, only states that have a number."""
    towers = client.get("/api/insights").json()["towers"]
    assert list(towers)[0] == "UP" and towers["UP"] == 20.759 and towers["TG"] == 17.446
    assert len(towers) == 31 and "LD" not in towers
    assert all(v >= 0 for v in towers.values())


def test_sample_only_known_tables():
    assert client.get("/api/tables/states/sample").json()["columns"][0] == "state_id"
    assert client.get('/api/tables/states;DROP/sample').status_code == 404
