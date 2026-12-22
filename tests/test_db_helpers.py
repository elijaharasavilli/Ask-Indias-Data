"""The safe ways to put values and table names into SQL (no string building with outside text)."""
import pytest

from app.db import SafeDB, UnsafeQuery

db = SafeDB()


def test_values_go_in_as_parameters():
    res = db.query("SELECT state_name FROM states WHERE state_id = ?", params=["KL"])
    assert res.rows == [["Kerala"]]
    # text that looks like SQL stays plain text
    assert db.query("SELECT count(*) FROM states WHERE state_id = ?", params=["KL' OR '1'='1"]).rows == [[0]]


def test_lists_go_in_as_one_parameter():
    res = db.query("SELECT state_id FROM states WHERE list_contains(?, state_id) ORDER BY 1", params=[["TN", "KL"]])
    assert [r[0] for r in res.rows] == ["KL", "TN"]


def test_only_real_tables_can_be_named():
    assert db.table_ref("states") == '"states"'
    with pytest.raises(UnsafeQuery):
        db.table_ref('states"; DROP TABLE states; --')
    with pytest.raises(UnsafeQuery):
        db.count("no_such_table")


def test_sample_and_count():
    assert db.count("states") == 36
    s = db.sample("states", 3)
    assert len(s.rows) == 3 and s.truncated
    assert "state_id" in s.columns


def test_row_limit_still_works():
    res = db.query("SELECT * FROM states", max_rows=5)
    assert len(res.rows) == 5 and res.truncated
