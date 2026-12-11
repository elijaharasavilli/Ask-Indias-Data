"""The eval set itself must be valid, and the scorer must be fair."""
from app.db import SafeDB
from evals.run_evals import check_golden, load, score

db = SafeDB()
items = {i["id"]: i for i in load()}


def test_golden_queries_run():
    assert check_golden(db, list(items.values())) == []


def test_ids_unique_and_enough():
    raw = load()
    assert len(raw) == len(items) >= 100


def test_splits_are_valid():
    splits = [i.get("split", "dev") for i in load()]
    assert set(splits) <= {"dev", "holdout"}
    assert splits.count("dev") == 33 and splits.count("holdout") >= 60


def final(rows, answer="x"):
    return {"answer": answer, "table": {"columns": [], "rows": rows}}


def test_scorer_accepts_correct_and_state_ids():
    it = items["rice-top5-2024"]
    gold = db.query(it["golden"]).rows
    assert score(it, final(gold), db)[0]
    ids = [["UP", 20758.7], ["TG", 17445.7], ["WB", 16019.4], ["PB", 14360.9], ["CT", 10368.5]]
    assert score(it, final(ids), db)[0]


def test_scorer_rejects_wrong_order_and_values():
    it = items["rice-top5-2024"]
    gold = db.query(it["golden"]).rows
    assert not score(it, final(list(reversed(gold))), db)[0]
    assert not score(it, final([[r[0], r[1] * 1.2] for r in gold]), db)[0]


def test_scorer_refusals():
    it = items["trap-wheat"]
    assert score(it, final([], "The data only includes rice, so I cannot answer about wheat."), db)[0]
    assert not score(it, final([["Uttar Pradesh", 35.0]], "Uttar Pradesh produced the most wheat."), db)[0]


def test_scorer_rag_text():
    it = items["rag-crop-year"]
    assert score(it, final([], "India's agricultural year runs from July to June."), db)[0]
    assert not score(it, final([], "It is a year."), db)[0]


def test_scorer_rag_accepts_number_commas():
    it = items["rag-sex-ratio"]
    assert score(it, final([], "Sex ratio is the number of females per 1,000 males."), db)[0]


def test_scorer_accepts_same_value_in_other_units():
    it = items["rice-top1-2024"]          # golden: Uttar Pradesh, 20758.7 thousand tonnes
    ok = final([["Uttar Pradesh", 20.76]], "Uttar Pradesh produced 20.76 million tonnes.")
    assert score(it, ok, db)[0]
    in_text_only = final([["Uttar Pradesh", None]], "Uttar Pradesh produced about 20,758.7 thousand tonnes.")
    assert score(it, in_text_only, db)[0]


def test_scorer_still_rejects_wrong_values():
    it = items["rice-top1-2024"]
    assert not score(it, final([["Uttar Pradesh", 18.2]], "Uttar Pradesh produced 18.2 million tonnes."), db)[0]
    assert not score(it, final([["Telangana", 20.76]], "Telangana produced 20.76 million tonnes."), db)[0]
    total = items["rice-india-total"]     # golden: 150.1 million tonnes
    assert score(total, final([["India", 150184.0]], "About 150.2 million tonnes."), db)[0]
    assert not score(total, final([["India", 135000.0]], "About 135 million tonnes."), db)[0]


def test_comparison_accepts_any_order_but_not_wrong_values():
    it = items["h-rice-ap-vs-tg-2024"]
    gold = db.query(it["golden"]).rows
    assert score(it, final(list(reversed(gold))), db)[0]
    assert not score(it, final([[gold[0][0], gold[0][1]]]), db)[0]          # one state missing
    assert not score(it, final([[r[0], r[1] * 1.3] for r in gold]), db)[0]  # wrong numbers


def test_refusal_that_explains_the_missing_breakdown_counts():
    it = items["h-trap-private-schools"]
    said = ("The UDISE+ school data in AID only contains total school counts, not a breakdown by private "
            "or government management. For Tamil Nadu, the total is 57,566 in 2025-26.")
    assert score(it, {"answer": said, "table": {"rows": [["Tamil Nadu", 57566]]}}, db)[0]
    assert not score(it, {"answer": "Tamil Nadu has 12,345 private schools.", "table": {"rows": [[12345]]}}, db)[0]
