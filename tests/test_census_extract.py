"""The small census extract must give exactly the same table as the original Census file."""
import glob

import pandas as pd
import pytest

from etl import build

HAVE_FILE = bool(glob.glob(str(build.RAW / build.CENSUS_FILE)))
HAVE_CSV = (build.RAW / build.CENSUS_CSV).exists()


@pytest.mark.skipif(not (HAVE_FILE and HAVE_CSV), reason="needs both the Census file and the extract")
def test_extract_matches_the_census_file():
    from_file = build.census_counts_from_xlsx().sort_values("state_id").reset_index(drop=True)
    from_csv = pd.read_csv(build.RAW / build.CENSUS_CSV).sort_values("state_id").reset_index(drop=True)
    pd.testing.assert_frame_equal(from_file, from_csv, check_dtype=False)


@pytest.mark.skipif(not HAVE_CSV, reason="the extract is made with: python -m etl.build --export-census")
def test_extract_has_one_row_per_state_and_only_totals():
    df = pd.read_csv(build.RAW / build.CENSUS_CSV)
    assert df["state_id"].is_unique and len(df) == 34  # 35 in 2011; DNH + Daman & Diu are one now
    assert list(df.columns) == ["state_id", *build.CENSUS_COUNTS, "rural_population"]
    assert (df["TOT_P"] == df["TOT_M"] + df["TOT_F"]).all()


def test_build_uses_the_extract_when_the_census_file_is_missing(tmp_path, monkeypatch):
    counts = pd.DataFrame([{"state_id": "KL", **{c: 10 for c in build.CENSUS_COUNTS}, "rural_population": 4}])
    counts["TOT_P"], counts["TOT_M"], counts["TOT_F"] = 20, 10, 10
    counts.to_csv(tmp_path / build.CENSUS_CSV, index=False)
    monkeypatch.setattr(build, "RAW", tmp_path)
    t = build.t_census()
    assert t.loc[0, "population"] == 20 and t.loc[0, "urban_population"] == 16
