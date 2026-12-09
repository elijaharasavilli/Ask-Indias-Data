"""Data-quality tests: the cleaned database must match official published figures."""
import pytest

from etl.build import build
from etl.states import norm, one_to_one_state, state_id


@pytest.fixture(scope="module")
def con(tmp_path_factory):
    return build(tmp_path_factory.mktemp("db") / "aid.duckdb")


def one(con, sql):
    return con.execute(sql).fetchone()[0]


# ---- state name matching -------------------------------------------------
@pytest.mark.parametrize("raw,code", [
    ("TAMILNADU", "TN"), ("Tamil Nadu", "TN"), ("NCT OF DELHI", "DL"), ("A&N Islands", "AN"),
    ("Andaman and Nicobar Islands", "AN"), ("ANDAMAN & NICOBAR (UT)", "AN"), ("Jammu & kashmir", "JK"),
    ("DADRA & NAGAR HAVELI AND DAMAN & DIU", "DH"), ("D&N Haveli and Daman & Diu", "DH"), ("LADAKH (UT)", "LA"),
])
def test_state_aliases(raw, code):
    assert state_id(raw) == code


def test_unknown_state_fails_loudly():
    with pytest.raises(KeyError):
        state_id("Atlantis")


def test_rainfall_one_to_one_only():
    assert one_to_one_state("Odisha") == "OR"
    assert one_to_one_state("Assam & Meghalaya") is None   # shared by two states
    assert one_to_one_state("East Uttar Pradesh") is None  # UP has two subdivisions


# ---- no roll-up rows, every state known ------------------------------------
@pytest.mark.parametrize("table", ["rice_production", "education", "hospital_beds", "vaccination",
                                   "census_2011", "population_2022"])
def test_all_state_ids_valid(con, table):
    bad = one(con, f"SELECT count(*) FROM {table} WHERE state_id NOT IN (SELECT state_id FROM states)")
    assert bad == 0


def test_one_row_per_state_and_period(con):
    assert one(con, "SELECT count(*) - count(DISTINCT (state_id, crop_year)) FROM rice_production") == 0
    assert one(con, "SELECT count(*) - count(DISTINCT (state_id, academic_year)) FROM education") == 0
    assert one(con, "SELECT count(*) - count(DISTINCT (subdivision, year)) FROM rainfall") == 0


# ---- numbers match official published figures ------------------------------
def test_census_india_population(con):
    # Census 2011: 1,210,854,977 persons (sum of the states equals the India row)
    assert one(con, "SELECT sum(population) FROM census_2011") == 1_210_854_977


def test_census_literacy(con):
    assert one(con, "SELECT literacy_rate_pct FROM census_2011 WHERE state_id='KL'") == pytest.approx(94.0, abs=0.05)
    assert one(con, "SELECT sex_ratio FROM census_2011 WHERE state_id='KL'") == 1084


def test_rice_sample_values(con):
    assert one(con, "SELECT production_thousand_tonnes FROM rice_production WHERE state_id='AP' AND crop_year='2004-05'") == 9601
    assert one(con, "SELECT production_thousand_tonnes FROM rice_production WHERE state_id='UP' AND crop_year='2024-25'") == 20758.7
    # Telangana did not exist before 2014: '.' must become missing, not zero
    assert one(con, "SELECT count(*) FROM rice_production WHERE state_id='TG' AND start_year < 2010") == 0


def test_udise_totals(con):
    # UDISE+ 2021-22 reported 14.89 lakh schools; 2024-25 reported 1.01 crore teachers
    assert one(con, "SELECT sum(schools) FROM education WHERE academic_year='2021-22'") == 1_489_115
    assert one(con, "SELECT sum(teachers) FROM education WHERE academic_year='2024-25'") == 10_122_420


def test_beds_per_lakh_andhra(con):
    v = one(con, """SELECT round(b.govt_beds_total / p.population_lakh, 2)
                    FROM hospital_beds b JOIN population_2022 p USING (state_id) WHERE state_id='AP'""")
    assert v == 75.15


def test_rainfall_counts(con):
    assert one(con, "SELECT count(DISTINCT subdivision) FROM rainfall") == 36
    assert one(con, "SELECT min(year) FROM rainfall") == 2000
    assert one(con, "SELECT max(year) FROM rainfall") == 2024


def test_norm():
    assert norm(" Jammu & Kashmir* ") == "JAMMU AND KASHMIR"
