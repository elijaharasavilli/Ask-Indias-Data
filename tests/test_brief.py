"""The one-page state brief and the public test questions: the numbers must be the numbers of the source tables."""
import json

import pytest
from fastapi.testclient import TestClient

from app import brief, questions
from app.api import app, db

client = TestClient(app)
line = lambda b, i: next(x for x in b["lines"] if x["id"] == i)  # noqa: E731


def test_numbers_match_the_tables():
    b = client.get("/api/brief/or").json()
    beds, people = db.query("SELECT govt_beds_total, population_lakh FROM hospital_beds JOIN population_2022 USING (state_id) WHERE state_id='OR'").rows[0]
    assert b["name"] == "Odisha" and line(b, "beds")["value"] == pytest.approx(beds / people)
    assert line(b, "literacy")["text"] == "72.9" and line(b, "population")["text"] == "461"
    measles = [r[0] for r in db.query("SELECT state_id FROM vaccination ORDER BY pct_measles DESC").rows]
    assert line(b, "measles")["rank"] == measles.index("OR") + 1 == 2
    assert {s["table_name"] for s in b["sources"]} >= {x["source"] for x in b["lines"]}


def test_every_state_has_a_page_and_gaps_are_said():
    all_states = client.get("/api/brief").json()
    assert len(all_states) == 36
    for s in all_states:
        b = brief.brief(db, s["id"])
        assert len(b["lines"]) == len(brief.LINES)
        for x in b["lines"]:
            assert (1 <= x["rank"] <= x["of"]) if x["value"] is not None else x["note"], (s["id"], x["id"])
    tg = brief.brief(db, "TG")
    assert line(tg, "literacy")["value"] is None and "2011" in line(tg, "literacy")["note"]


def test_fewer_students_per_teacher_is_better():
    ptr = {r[0]: r[1] for r in db.query("SELECT state_id, ptr_secondary FROM education WHERE academic_year='2025-26'").rows}
    best, worst = min(ptr, key=ptr.get), max(ptr, key=ptr.get)
    assert line(brief.brief(db, best), "ptr")["rank"] == 1
    assert line(brief.brief(db, worst), "ptr")["place"] == "last"


def test_the_old_andhra_pradesh_is_not_compared_with_the_new_one():
    """Until 2009-10 its rice includes Telangana. A chart from 2004 would show a big fall that never happened."""
    b = brief.brief(db, "AP")
    rice = next(c for c in b["charts"] if c["id"] == "rice")
    assert rice["points"][0][0] == "2010-11" and "Telangana" in rice["text"] and "Telangana" in line(b, "literacy")["note"]


@pytest.mark.parametrize("q,want", [
    ("Give me a one-page brief on Odisha", "OR"), ("brief andhra pradesh please", "AP"), ("Overview of Jammu & Kashmir", "JK"),
    ("profile of the state of West Bengal", "WB"), ("Summary of rice in Punjab", None), ("Compare Punjab and Bihar in a report", None),
    ("Which 5 states produced the most rice in 2024-25?", None), ("Give me a brief", None)])
def test_only_a_plain_request_for_a_state_becomes_a_brief(q, want):
    assert brief.asked_for(q, db) == want


def test_no_test_question_is_taken_over_by_the_brief():
    assert [q["id"] for q in questions.load() if brief.asked_for(q["question"], db)] == []


def test_asking_for_a_brief_needs_no_ai():
    r = client.post("/api/ask", json={"question": "Give me a brief on Odisha"})
    ev = [json.loads(x[6:]) for x in r.text.splitlines() if x.startswith("data: ")]
    assert ev[-1]["type"] == "answer" and ev[-1]["brief"] == "OR" and ev[-1]["table"]["rows"] and ev[-1]["qid"]


def test_unknown_state_and_question():
    assert client.get("/api/brief/XX").status_code == 404 and client.get("/api/tests/nope").status_code == 404


def test_the_public_scores_belong_to_the_public_questions():
    d = client.get("/api/tests").json()
    for s in d["scoreboard"]["sets"]:
        assert s["questions"] == sum(q["set"] == s["id"] for q in d["questions"]) and 0 <= s["correct"] <= s["questions"]
    assert len(d["questions"]) == 105 and "sql" not in d["questions"][0]


def test_every_checked_query_still_runs():
    for q in questions.load():
        t = questions.truth(db, q["id"])
        assert t["refuse"] or t["words"] or t["table"]["rows"], q["id"]
