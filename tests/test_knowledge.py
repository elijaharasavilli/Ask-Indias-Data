"""Retrieval quality: each question must find the right passage first."""
import pytest

from app.knowledge import passages, search_docs


def test_every_passage_has_source():
    ps = passages()
    assert len(ps) >= 12
    assert all(p.source and p.text for p in ps)


@pytest.mark.parametrize("q,title", [
    ("What does PTR mean?", "Pupil-teacher ratio (PTR)"),
    ("how is literacy rate calculated", "Literacy rate (Census of India)"),
    ("why is Telangana missing in the 2011 census", "Census 2011 boundaries"),
    ("what is a crop year", "Crop year (agricultural year)"),
    ("do you have wheat production", "What AID cannot answer"),
    ("are private hospitals included", "Government hospitals and beds"),
    ("what is NFHS", "Child vaccination coverage (NFHS-5)"),
    ("how many lakh make a crore", "Units used in AID"),
    ("what is a meteorological subdivision", "Rainfall and IMD meteorological subdivisions"),
    ("females per 1000 males", "Sex ratio and child sex ratio"),
])
def test_top_hit(q, title):
    assert search_docs(q, 1)[0]["title"] == title


def test_no_match_returns_empty():
    assert search_docs("zzzz qqqq") == []
