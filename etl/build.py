"""Build data/aid.duckdb from the official source files in data/raw/.

Run:  python -m etl.build
Every table is keyed by state_id (ISO 3166-2:IN) plus a clear period column,
so the agent can join tables safely. Roll-up rows (ALL INDIA) are removed,
'.' (not applicable) and '-' (not available) become NULL.
"""
from __future__ import annotations

import glob
import os
from pathlib import Path

import duckdb
import openpyxl
import pandas as pd

from etl.states import (
    STATES,
    SUBDIVISION_ALIASES,
    SUBDIVISIONS,
    is_rollup,
    one_to_one_state,
    state_id,
)

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
DB = ROOT / "data" / "aid.duckdb"


def find(pattern: str) -> Path:
    hits = glob.glob(str(RAW / pattern))
    if len(hits) != 1:
        raise FileNotFoundError(f"Expected one file matching {pattern} in {RAW}, found {hits}")
    return Path(hits[0])


def num(v):
    """Numbers stay numbers; '.', '-', 'na', '' become None."""
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip().replace(",", "")
    try:
        return float(s)
    except ValueError:
        return None


def rows(path: Path, sheet: str | None = None) -> list[list]:
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    ws = wb[sheet] if sheet else wb.worksheets[0]
    return [list(r) for r in ws.iter_rows(values_only=True)]


def rbi_wide(path: Path) -> pd.DataFrame:
    """RBI Handbook tables: 'State/Union Territory' header, one column per period,
    split over several sheets. Returns long format: name, period, value."""
    out = []
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    for ws in wb.worksheets:
        rs = [list(r) for r in ws.iter_rows(values_only=True)]
        hi = next(i for i, r in enumerate(rs) if r and str(r[1] if r[0] is None else r[0]).strip().startswith("State/Union"))
        start = 1 if rs[hi][0] is None else 0
        header = rs[hi][start:]
        for r in rs[hi + 1:]:
            r = r[start:]
            name = r[0]
            if name is None or not isinstance(name, str):
                continue
            name = name.strip()
            if is_rollup(name):
                continue
            if name.startswith(("-", ".", "Note", "Source")) or ":" in name:
                continue
            for period, v in zip(header[1:], r[1:]):
                if period is None:
                    continue
                out.append((name, str(period).strip(), num(v)))
    return pd.DataFrame(out, columns=["name", "period", "value"])


def english_last(r: list) -> str | None:
    """MoSPI bilingual tables keep the English state name in the last filled cell."""
    vals = [c for c in r if c is not None and str(c).strip()]
    return str(vals[-1]).strip() if vals and isinstance(vals[-1], str) else None


# ---------------------------------------------------------------- tables

def t_states() -> pd.DataFrame:
    return pd.DataFrame([(k, n, t) for k, (n, t) in STATES.items()],
                        columns=["state_id", "state_name", "state_type"])


def t_rice() -> pd.DataFrame:
    df = rbi_wide(find("*58T_*.XLSX"))
    df["state_id"] = df["name"].map(state_id)
    df["crop_year"] = df["period"]
    df["start_year"] = df["period"].str[:4].astype(int)
    df = df.rename(columns={"value": "production_thousand_tonnes"})
    return df[["state_id", "crop_year", "start_year", "production_thousand_tonnes"]].dropna()


def t_rainfall() -> pd.DataFrame:
    df = rbi_wide(find("*102T_*.XLSX"))
    df["subdivision"] = df["name"].map(lambda n: SUBDIVISION_ALIASES.get(n, n))
    unknown = set(df["subdivision"]) - set(SUBDIVISIONS)
    if unknown:
        raise KeyError(f"Unknown rainfall subdivisions: {unknown}")
    df["year"] = df["period"].astype(float).astype(int)
    df["states_covered"] = df["subdivision"].map(lambda s: ",".join(SUBDIVISIONS[s]))
    df["state_id"] = df["subdivision"].map(one_to_one_state)  # NULL unless 1 subdivision = 1 state
    df = df.rename(columns={"value": "rainfall_mm"})
    return df[["subdivision", "year", "rainfall_mm", "states_covered", "state_id"]].dropna(subset=["rainfall_mm"])


UDISE_YEARS = {8: "2021-22", 9: "2022-23", 10: "2023-24", 11: "2024-25", 12: "2025-26"}


def t_education() -> pd.DataFrame:
    df = pd.read_csv(find("*udise-education-highlights*.csv"), dtype={"regionCode": str})
    df["state_id"] = df["regionName"].map(state_id)
    df["academic_year"] = df["yearId"].map(UDISE_YEARS)
    if df["academic_year"].isna().any():
        raise ValueError(f"Unknown UDISE yearId: {sorted(set(df['yearId']) - set(UDISE_YEARS))}")
    df["start_year"] = df["academic_year"].str[:4].astype(int)
    df = df.rename(columns={"totSch": "schools", "tenrF2Sec": "enrolment", "ttch": "teachers",
                            "foundation": "ptr_foundational", "preparatory": "ptr_preparatory",
                            "middle": "ptr_middle", "secondary": "ptr_secondary"})
    df["teachers"] = df["teachers"].astype("Int64")
    return df[["state_id", "academic_year", "start_year", "schools", "enrolment", "teachers",
               "ptr_foundational", "ptr_preparatory", "ptr_middle", "ptr_secondary"]]


def t_beds() -> pd.DataFrame:
    out = []
    for r in rows(find("*17T_*.XLSX")):
        r = [c for c in r if c is not None]
        if len(r) == 7 and isinstance(r[0], str) and not is_rollup(r[0]) and num(r[3]) is not None:
            out.append([state_id(r[0]), 2022] + [num(x) for x in r[1:]])
    return pd.DataFrame(out, columns=["state_id", "as_of_year", "govt_hospitals_rural", "govt_hospitals_urban",
                                      "govt_hospitals_total", "govt_beds_rural", "govt_beds_urban", "govt_beds_total"])


def t_vaccination() -> pd.DataFrame:
    out = []
    for r in rows(find("*3.23.xlsx")):
        name = english_last(r)
        vals = [num(c) for c in r if num(c) is not None]
        if name and len(vals) == 5 and not is_rollup(name):
            try:
                out.append([state_id(name), "NFHS-5 (2019-21)"] + vals)
            except KeyError:
                continue  # footnote rows
    return pd.DataFrame(out, columns=["state_id", "survey", "pct_hepatitis_b", "pct_bcg", "pct_penta_dpt",
                                      "pct_polio", "pct_measles"])


CENSUS_FILE = "*DDW_PCA0000_2011*.xlsx"
CENSUS_CSV = "AID-derived-census-2011-state-counts.csv"
CENSUS_COUNTS = ["No_HH", "TOT_P", "TOT_M", "TOT_F", "P_06", "M_06", "F_06", "P_LIT", "M_LIT", "F_LIT",
                 "TOT_WORK_P", "MAIN_CL_P", "MAIN_AL_P"]


def census_counts_from_xlsx() -> pd.DataFrame:
    """State totals (and rural population) from the Census 2011 Primary Census Abstract file."""
    rs = rows(find(CENSUS_FILE))
    df = pd.DataFrame(rs[1:], columns=rs[0])
    df = df[df["Level"] == "STATE"]
    df[CENSUS_COUNTS] = df[CENSUS_COUNTS].apply(pd.to_numeric)
    df["state_id"] = df["Name"].map(state_id)
    tot = df[df["TRU"] == "Total"].groupby("state_id")[CENSUS_COUNTS].sum()   # DNH + Daman&Diu add up to DH
    rural = df[df["TRU"] == "Rural"].groupby("state_id")["TOT_P"].sum().rename("rural_population")
    return tot.join(rural).reset_index()


def census_counts() -> pd.DataFrame:
    """The original Census file when it is in data/raw, else AID's small extract of the same state totals.

    censusindia.gov.in refuses some servers (GitHub, Render), so builds there use the extract."""
    if glob.glob(str(RAW / CENSUS_FILE)):
        return census_counts_from_xlsx()
    return pd.read_csv(RAW / CENSUS_CSV)


def export_census_counts() -> Path:
    """Write the state totals AID uses to data/raw/AID-derived-census-2011-state-counts.csv."""
    out = RAW / CENSUS_CSV
    census_counts_from_xlsx().to_csv(out, index=False)
    return out


def t_census() -> pd.DataFrame:
    t = census_counts()
    t["urban_population"] = t["TOT_P"] - t["rural_population"]
    t["literacy_rate_pct"] = (100 * t["P_LIT"] / (t["TOT_P"] - t["P_06"])).round(2)
    t["male_literacy_pct"] = (100 * t["M_LIT"] / (t["TOT_M"] - t["M_06"])).round(2)
    t["female_literacy_pct"] = (100 * t["F_LIT"] / (t["TOT_F"] - t["F_06"])).round(2)
    t["sex_ratio"] = (1000 * t["TOT_F"] / t["TOT_M"]).round(0)
    t["child_sex_ratio"] = (1000 * t["F_06"] / t["M_06"]).round(0)
    t["year"] = 2011
    t["boundary_note"] = t["state_id"].map({
        "AP": "2011 Andhra Pradesh includes present-day Telangana",
        "JK": "2011 Jammu and Kashmir includes present-day Ladakh",
    })
    t = t.rename(columns={"No_HH": "households", "TOT_P": "population", "TOT_M": "males", "TOT_F": "females",
                          "P_06": "population_0_6", "P_LIT": "literates", "TOT_WORK_P": "workers",
                          "MAIN_CL_P": "main_cultivators", "MAIN_AL_P": "main_agri_labourers"})
    return t[["state_id", "year", "households", "population", "males", "females", "population_0_6",
              "rural_population", "urban_population", "literates", "literacy_rate_pct", "male_literacy_pct",
              "female_literacy_pct", "sex_ratio", "child_sex_ratio", "workers", "main_cultivators",
              "main_agri_labourers", "boundary_note"]]


def t_population_2022() -> pd.DataFrame:
    df = pd.read_csv(find("*NCRB-projected-population-2022.csv"))
    df["state_id"] = df["STATE/UT"].map(state_id)
    df["year"] = 2022
    return df.rename(columns={"2022": "population_lakh"})[["state_id", "year", "population_lakh"]]


SOURCES = [
    ("rice_production", "RBI Handbook Table 58: State-wise Production of Foodgrains - Rice", "RBI; Ministry of Agriculture and Farmers' Welfare",
     "https://www.rbi.org.in/scripts/PublicationsView.aspx?id=23507", "thousand tonnes; crop year (e.g. 2019-20)"),
    ("rainfall", "RBI Handbook Table 102: Sub-Division-wise Annual Rainfall", "RBI; India Meteorological Department",
     "https://www.rbi.org.in/Scripts/PublicationsView.aspx?id=23551", "mm; calendar year; IMD meteorological subdivisions"),
    ("education", "UDISE+ Data Highlights (state-wise)", "Ministry of Education, UDISE+",
     "https://dashboard.udiseplus.gov.in/report2026/", "counts and pupil-teacher ratios; academic year"),
    ("hospital_beds", "RBI Handbook Table 17: State-wise Number of Government Hospitals and Beds", "RBI; CBHI, Ministry of Health",
     "https://www.rbi.org.in/scripts/PublicationsView.aspx?id=23466", "counts, government only, as on 31 Dec 2022"),
    ("vaccination", "Children in India 2025, Table 3.23: Child vaccination coverage (NFHS-5)", "MoSPI; NFHS-5, Ministry of Health",
     "https://esankhyiki.mospi.gov.in/catalogue-main/catalogue?product=Children%20in%20India", "% of children aged 12-23 months; 2019-21"),
    ("census_2011", "Census 2011 Primary Census Abstract (state level)", "Office of the Registrar General & Census Commissioner, India",
     "https://censusindia.gov.in/nada/index.php/catalog/6191", "persons; 2011 boundaries"),
    ("population_2022", "NCRB Crime in India 2022, projected population annexure", "National Crime Records Bureau",
     "https://www.ncrb.mha.gov.in/", "lakh persons; 2022 estimate"),
]


def build(db_path: Path = DB) -> duckdb.DuckDBPyConnection:
    tables = {
        "states": t_states(), "rice_production": t_rice(), "rainfall": t_rainfall(),
        "education": t_education(), "hospital_beds": t_beds(), "vaccination": t_vaccination(),
        "census_2011": t_census(), "population_2022": t_population_2022(),
        "sources": pd.DataFrame(SOURCES, columns=["table_name", "title", "organisation", "url", "units"]),
    }
    db_path.parent.mkdir(parents=True, exist_ok=True)
    if db_path.exists():
        os.remove(db_path)
    con = duckdb.connect(str(db_path))
    for name, df in tables.items():
        con.from_df(df).create(name)  # no SQL text needed for the table name
    # One state-level rainfall view: only where a subdivision maps 1:1 to a state.
    con.execute("""CREATE VIEW rainfall_state AS
        SELECT state_id, year, rainfall_mm FROM rainfall WHERE state_id IS NOT NULL""")
    return con


if __name__ == "__main__":
    import sys

    if "--export-census" in sys.argv:  # once, on a computer that has the original Census file
        print("wrote", export_census_counts())
        raise SystemExit(0)
    con = build()
    for (t,) in con.execute("SELECT table_name FROM information_schema.tables ORDER BY 1").fetchall():
        n = con.table(t).shape[0]
        print(f"{t:18s} {n:6d} rows")
