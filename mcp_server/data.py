"""Everything the MCP tools know about the data: metrics, yearly series, state names, sources.

All SQL here is fixed text written by us. User input never goes into it, except state codes,
and those are checked against the real list of 36 codes first.
The database is read-only and never changes while the server runs, so results are cached.
"""
from __future__ import annotations

import difflib
import re
import unicodedata
from functools import lru_cache
from typing import Any

import duckdb

from app.catalog import TABLE_NOTES
from app.db import SafeDB, UnsafeQuery
from etl.states import norm
from etl.states import state_id as _state_id_from_name


class DataError(ValueError):
    """A problem the AI can fix (unknown state, bad SQL...). The message is written for the AI."""


# ---------------------------------------------------------------- database
@lru_cache(maxsize=1)
def db() -> SafeDB:
    return SafeDB()


def safe_query(sql: str, max_rows: int):
    """Run user SQL; every failure becomes a clear message the AI can read and fix."""
    try:
        return db().query(sql, max_rows=max_rows)
    except UnsafeQuery as e:
        raise DataError(f"Query refused: {e}") from e
    except TimeoutError as e:
        raise DataError(str(e) + " Simplify the query or add filters.") from e
    except duckdb.Error as e:
        raise DataError(f"SQL error: {e}. Check table and column names with describe_dataset.") from e


def table(res) -> dict[str, Any]:
    return {"columns": res.columns, "rows": res.rows, "row_count": len(res.rows), "truncated": res.truncated}


def tables_in(sql: str) -> list[str]:
    """Which known tables a query touches (for citing sources). Word match, so it never misses one."""
    words = set(re.findall(r"[a-z_0-9]+", sql.lower()))
    found = [t for t in TABLE_NOTES if t in words]
    if "rainfall_state" in found and "rainfall" not in found:
        found.append("rainfall")  # the view is built from the rainfall table
    return found


@lru_cache(maxsize=1)
def _all_sources() -> dict[str, dict]:
    res = db().query("SELECT table_name, title, organisation, url, units FROM sources")
    return {r[0]: dict(zip(res.columns, r, strict=True)) for r in res.rows}


def sources(tables: list[str]) -> list[dict]:
    by = _all_sources()
    want = sorted({t for t in tables if t in TABLE_NOTES and t not in ("states", "sources")})
    return [dict(by[t]) for t in want if t in by]


@lru_cache(maxsize=1)
def row_counts() -> dict[str, int]:
    d = db()
    return {t: d.count(t) for t in d.tables()}


# ---------------------------------------------------------------- states
@lru_cache(maxsize=1)
def states() -> dict[str, str]:
    res = db().query("SELECT state_id, state_name FROM states ORDER BY state_id")
    return {r[0]: r[1] for r in res.rows}


# Extra spellings people type (normalised with etl.states.norm before use).
_ALIAS_RAW = {
    "orissa": "OR", "pondicherry": "PY", "pondy": "PY", "uttaranchal": "UT", "delhi ncr": "DL", "new delhi": "DL",
    "nct": "DL", "j&k": "JK", "j and k": "JK", "jammu": "JK", "kashmir": "JK", "andhra": "AP", "tamilnadu": "TN",
    "tamil": "TN", "bengal": "WB", "west bangal": "WB", "telengana": "TG", "telangana state": "TG",
    "chattisgarh": "CT", "chhatisgarh": "CT", "chhattisgarh": "CT", "maharastra": "MH", "andaman": "AN",
    "a&n": "AN", "a and n": "AN", "nicobar": "AN", "dnh": "DH", "daman": "DH", "diu": "DH", "dadra": "DH",
    "dnhdd": "DH", "lakshadeep": "LD", "himachal": "HP", "arunachal": "AR", "madhya": "MP", "uttar": "UP",
    "kerela": "KL", "karnatak": "KA", "gujrat": "GJ", "rajastan": "RJ", "jharkand": "JH", "megalaya": "ML",
}
ALIASES = {norm(k): v for k, v in _ALIAS_RAW.items()}

# State names in Indian scripts, so "తెలంగాణ" or "तमिलनाडु" work too (Hindi for all, Telugu and Tamil for most).
NATIVE_NAMES: dict[str, list[str]] = {
    "AN": ["अंडमान और निकोबार", "अंडमान निकोबार"],
    "AP": ["आंध्र प्रदेश", "ఆంధ్రప్రదేశ్", "ఆంధ్ర ప్రదేశ్", "ఆంధ్ర", "ஆந்திரப் பிரதேசம்", "ஆந்திரா"],
    "AR": ["अरुणाचल प्रदेश"],
    "AS": ["असम", "అస్సాం", "அசாம்"],
    "BR": ["बिहार", "బీహార్", "பீகார்"],
    "CH": ["चंडीगढ़", "చండీగఢ్"],
    "CT": ["छत्तीसगढ़", "ఛత్తీస్‌గఢ్", "ఛత్తీస్గఢ్"],
    "DH": ["दादरा और नगर हवेली", "दमन और दीव"],
    "DL": ["दिल्ली", "ఢిల్లీ", "டெல்லி", "தில்லி"],
    "GA": ["गोवा", "గోవా", "கோவா"],
    "GJ": ["गुजरात", "గుజరాత్", "குஜராத்"],
    "HP": ["हिमाचल प्रदेश", "హిమాచల్ ప్రదేశ్"],
    "HR": ["हरियाणा", "హర్యానా", "ஹரியானா"],
    "JH": ["झारखंड", "झारखण्ड", "జార్ఖండ్"],
    "JK": ["जम्मू और कश्मीर", "जम्मू कश्मीर", "జమ్మూ కాశ్మీర్", "ஜம்மு காஷ்மீர்"],
    "KA": ["कर्नाटक", "కర్ణాటక", "கர்நாடகா", "கர்நாடகம்"],
    "KL": ["केरल", "కేరళ", "கேரளா", "கேரளம்"],
    "LA": ["लद्दाख", "లడఖ్"],
    "LD": ["लक्षद्वीप"],
    "MH": ["महाराष्ट्र", "మహారాష్ట్ర", "மகாராஷ்டிரா"],
    "ML": ["मेघालय"],
    "MN": ["मणिपुर"],
    "MP": ["मध्य प्रदेश", "మధ్యప్రదేశ్", "మధ్య ప్రదేశ్", "மத்தியப் பிரதேசம்"],
    "MZ": ["मिज़ोरम", "मिजोरम"],
    "NL": ["नागालैंड"],
    "OR": ["ओडिशा", "उड़ीसा", "ఒడిశా", "ஒடிசா"],
    "PB": ["पंजाब", "పంజాబ్", "பஞ்சாப்"],
    "PY": ["पुडुचेरी", "పుదుచ్చేరి", "புதுச்சேரி"],
    "RJ": ["राजस्थान", "రాజస్థాన్", "ராஜஸ்தான்"],
    "SK": ["सिक्किम"],
    "TG": ["तेलंगाना", "తెలంగాణ", "తెలంగాణా", "தெலங்கானா", "தெலுங்கானா"],
    "TN": ["तमिलनाडु", "तमिल नाडु", "తమిళనాడు", "தமிழ்நாடு", "தமிழகம்"],
    "TR": ["त्रिपुरा"],
    "UP": ["उत्तर प्रदेश", "ఉత్తరప్రదేశ్", "ఉత్తర ప్రదేశ్", "உத்தரப் பிரதேசம்"],
    "UT": ["उत्तराखंड", "उत्तराखण्ड", "ఉత్తరాఖండ్"],
    "WB": ["पश्चिम बंगाल", "పశ్చిమ బెంగాల్", "மேற்கு வங்காளம்", "மேற்கு வங்கம்"],
}


def _native_key(s: str) -> str:
    """Drop spaces, zero-width joiners and punctuation, so 'ఆంధ్ర ప్రదేశ్' = 'ఆంధ్రప్రదేశ్'."""
    s = unicodedata.normalize("NFC", s)
    return "".join(ch for ch in s if unicodedata.category(ch)[0] in "LM")


_NATIVE = sorted(((_native_key(n), sid) for sid, names in NATIVE_NAMES.items() for n in names), key=lambda x: -len(x[0]))


def _has_indic(text: str) -> bool:
    return any("ऀ" <= ch <= "෿" for ch in text)


def _from_indic(t: str, text: str) -> str:
    key = _native_key(t)
    for name, sid in _NATIVE:  # longest names first, so "ఆంధ్రప్రదేశ్" wins over "ఆంధ్ర"
        if name and (key == name or name in key):
            return sid
    raise DataError(f"Unknown state: {text!r}. Try the English name, "
                    "or call find_state with no text to list all states.")


def _exact_english(t: str, all_states: dict[str, str]) -> str | None:
    n = norm(t)
    if n in ALIASES:
        return ALIASES[n]
    for sid, name in all_states.items():
        if norm(name) == n:
            return sid
    try:
        return _state_id_from_name(t)
    except KeyError:
        return None


def _from_typo(t: str, text: str, all_states: dict[str, str]) -> str:
    """Typos: "Maharastra", "Telengana", "Karnatka". Close enough wins; otherwise suggest."""
    n = norm(t)
    names = {norm(name): sid for sid, name in all_states.items()} | ALIASES
    close = difflib.get_close_matches(n, list(names), n=3, cutoff=0.8)
    if close and (len(close) == 1 or names[close[0]] == names[close[1]] or
                  difflib.SequenceMatcher(None, n, close[0]).ratio() >= 0.88):
        return names[close[0]]
    maybe = difflib.get_close_matches(n, list(names), n=5, cutoff=0.5)
    sugg = list(dict.fromkeys(f"{all_states[names[m]]} ({names[m]})" for m in maybe))
    hint = f" Did you mean: {', '.join(sugg)}?" if sugg else " Call find_state with no text to list all states."
    raise DataError(f"Unknown state: {text!r}.{hint}")


def resolve_state(text: str) -> str:
    """Any spelling, code, typo or Indian-script name -> ISO code. Raises DataError with suggestions."""
    t = (text or "").strip()
    all_states = states()
    if not t:
        raise DataError("No state given. Call find_state with no text to list all states.")
    if t.upper() in all_states:
        return t.upper()
    if _has_indic(t):
        return _from_indic(t, text)
    return _exact_english(t, all_states) or _from_typo(t, text, all_states)


def state_list_sql(ids: list[str]) -> str:
    """'KL','TN' for an IN (...) list. Only real 2-letter codes get through."""
    good = [i for i in ids if i in states() and re.fullmatch(r"[A-Z]{2}", i)]
    if len(good) != len(ids):
        raise DataError(f"Bad state codes: {ids}")
    return ", ".join(f"'{i}'" for i in good)


# ---------------------------------------------------------------- ready-made metrics (latest period)
# Each SQL returns state_id, value, period for every state that has data.
METRICS: dict[str, dict[str, Any]] = {
    "rice_production": {
        "label": "Rice production", "unit": "thousand tonnes", "tables": ["rice_production"],
        "sql": "SELECT state_id, production_thousand_tonnes, crop_year FROM rice_production "
               "WHERE start_year = (SELECT max(start_year) FROM rice_production)"},
    "rainfall_mm": {
        "label": "Annual rainfall (only states covered by one IMD subdivision)", "unit": "mm", "tables": ["rainfall"],
        "sql": "SELECT state_id, rainfall_mm, CAST(year AS VARCHAR) FROM rainfall_state "
               "WHERE year = (SELECT max(year) FROM rainfall_state)"},
    "schools": {
        "label": "Number of schools", "unit": "schools", "tables": ["education"],
        "sql": "SELECT state_id, schools, academic_year FROM education WHERE start_year = (SELECT max(start_year) FROM education)"},
    "enrolment": {
        "label": "School enrolment", "unit": "students", "tables": ["education"],
        "sql": "SELECT state_id, enrolment, academic_year FROM education WHERE start_year = (SELECT max(start_year) FROM education)"},
    "teachers": {
        "label": "School teachers", "unit": "teachers", "tables": ["education"],
        "sql": "SELECT state_id, teachers, academic_year FROM education WHERE start_year = (SELECT max(start_year) FROM education)"},
    "students_per_teacher": {
        "label": "Students per teacher (derived: enrolment / teachers)", "unit": "students per teacher",
        "tables": ["education"], "lower_is_better": True,
        "sql": "SELECT state_id, round(enrolment / NULLIF(teachers, 0), 1), academic_year FROM education "
               "WHERE start_year = (SELECT max(start_year) FROM education)"},
    "ptr_secondary": {
        "label": "Pupil-teacher ratio, secondary (official)", "unit": "pupils per teacher", "tables": ["education"],
        "lower_is_better": True,
        "sql": "SELECT state_id, ptr_secondary, academic_year FROM education WHERE start_year = (SELECT max(start_year) FROM education)"},
    "govt_hospitals": {
        "label": "Government hospitals", "unit": "hospitals", "tables": ["hospital_beds"],
        "sql": "SELECT state_id, govt_hospitals_total, '31 Dec ' || as_of_year FROM hospital_beds"},
    "govt_beds_total": {
        "label": "Government hospital beds", "unit": "beds", "tables": ["hospital_beds"],
        "sql": "SELECT state_id, govt_beds_total, '31 Dec ' || as_of_year FROM hospital_beds"},
    "govt_beds_per_lakh": {
        "label": "Government hospital beds per lakh people (beds 2022 / NCRB projected population 2022)",
        "unit": "beds per lakh", "tables": ["hospital_beds", "population_2022"],
        "sql": "SELECT b.state_id, round(b.govt_beds_total / NULLIF(p.population_lakh, 0), 1), '2022' "
               "FROM hospital_beds b JOIN population_2022 p USING (state_id)"},
    "measles_vaccination_pct": {
        "label": "Children 12-23 months vaccinated against measles", "unit": "%", "tables": ["vaccination"],
        "sql": "SELECT state_id, pct_measles, survey FROM vaccination"},
    "bcg_vaccination_pct": {
        "label": "Children 12-23 months given BCG", "unit": "%", "tables": ["vaccination"],
        "sql": "SELECT state_id, pct_bcg, survey FROM vaccination"},
    "penta_dpt_vaccination_pct": {
        "label": "Children 12-23 months given 3 doses of penta/DPT", "unit": "%", "tables": ["vaccination"],
        "sql": "SELECT state_id, pct_penta_dpt, survey FROM vaccination"},
    "population_lakh_2022": {
        "label": "Projected population 2022 (NCRB)", "unit": "lakh persons", "tables": ["population_2022"],
        "sql": "SELECT state_id, population_lakh, '2022' FROM population_2022"},
    "literacy_rate_2011": {
        "label": "Literacy rate, Census 2011 (2011 boundaries)", "unit": "%", "tables": ["census_2011"],
        "sql": "SELECT state_id, literacy_rate_pct, '2011' FROM census_2011"},
    "female_literacy_rate_2011": {
        "label": "Female literacy rate, Census 2011 (2011 boundaries)", "unit": "%", "tables": ["census_2011"],
        "sql": "SELECT state_id, female_literacy_pct, '2011' FROM census_2011"},
    "sex_ratio_2011": {
        "label": "Sex ratio, Census 2011 (females per 1000 males)", "unit": "females per 1000 males",
        "tables": ["census_2011"], "sql": "SELECT state_id, sex_ratio, '2011' FROM census_2011"},
    "child_sex_ratio_2011": {
        "label": "Child sex ratio 0-6 years, Census 2011 (girls per 1000 boys)", "unit": "girls per 1000 boys",
        "tables": ["census_2011"], "sql": "SELECT state_id, child_sex_ratio, '2011' FROM census_2011"},
    # Per-person versions (the per-person toggle in the chart switches between a total and its partner).
    "rice_kg_per_person": {
        "label": "Rice production per person (latest crop year / NCRB population 2022)", "unit": "kg per person",
        "tables": ["rice_production", "population_2022"],
        "sql": "SELECT r.state_id, round(r.production_thousand_tonnes * 10 / NULLIF(p.population_lakh, 0), 1), "
               "r.crop_year FROM rice_production r JOIN population_2022 p USING (state_id) "
               "WHERE r.start_year = (SELECT max(start_year) FROM rice_production)"},
    "schools_per_lakh": {
        "label": "Schools per lakh people (latest UDISE+ year / NCRB population 2022)", "unit": "schools per lakh",
        "tables": ["education", "population_2022"],
        "sql": "SELECT e.state_id, round(e.schools / NULLIF(p.population_lakh, 0), 1), e.academic_year "
               "FROM education e JOIN population_2022 p USING (state_id) WHERE e.start_year = (SELECT max(start_year) FROM education)"},
    "teachers_per_lakh": {
        "label": "School teachers per lakh people (latest UDISE+ year / NCRB population 2022)",
        "unit": "teachers per lakh", "tables": ["education", "population_2022"],
        "sql": "SELECT e.state_id, round(e.teachers / NULLIF(p.population_lakh, 0), 1), e.academic_year "
               "FROM education e JOIN population_2022 p USING (state_id) WHERE e.start_year = (SELECT max(start_year) FROM education)"},
    "govt_hospitals_per_lakh": {
        "label": "Government hospitals per lakh people (2022)", "unit": "hospitals per lakh",
        "tables": ["hospital_beds", "population_2022"],
        "sql": "SELECT b.state_id, round(b.govt_hospitals_total / NULLIF(p.population_lakh, 0), 2), '2022' "
               "FROM hospital_beds b JOIN population_2022 p USING (state_id)"},
}

# total -> per-person partner (and back), for the chart's per-person toggle and compare_states(per_person=True)
PER_PERSON = {"rice_production": "rice_kg_per_person", "schools": "schools_per_lakh", "teachers": "teachers_per_lakh",
              "govt_hospitals": "govt_hospitals_per_lakh", "govt_beds_total": "govt_beds_per_lakh"}
TOTAL_OF = {v: k for k, v in PER_PERSON.items()}

# The real all-India figure, where it can be computed honestly from the same tables (a ratio of sums, not an
# average of state ratios). Other metrics use the median state instead, and say so.
NATIONAL_SQL = {
    "students_per_teacher": "SELECT round(sum(enrolment) / sum(teachers), 1) FROM education "
                            "WHERE start_year = (SELECT max(start_year) FROM education)",
    "govt_beds_per_lakh": "SELECT round(sum(b.govt_beds_total) / sum(p.population_lakh), 1) "
                          "FROM hospital_beds b JOIN population_2022 p USING (state_id)",
    "govt_hospitals_per_lakh": "SELECT round(sum(b.govt_hospitals_total) / sum(p.population_lakh), 2) "
                               "FROM hospital_beds b JOIN population_2022 p USING (state_id)",
    "schools_per_lakh": "SELECT round(sum(e.schools) / sum(p.population_lakh), 1) FROM education e JOIN population_2022 p USING (state_id) "
                        "WHERE e.start_year = (SELECT max(start_year) FROM education)",
    "teachers_per_lakh": "SELECT round(sum(e.teachers) / sum(p.population_lakh), 1) FROM education e JOIN population_2022 p USING (state_id) "
                         "WHERE e.start_year = (SELECT max(start_year) FROM education)",
    "rice_kg_per_person": "SELECT round(sum(r.production_thousand_tonnes) * 10 / sum(p.population_lakh), 1) "
                          "FROM rice_production r JOIN population_2022 p USING (state_id) "
                          "WHERE r.start_year = (SELECT max(start_year) FROM rice_production)",
    "literacy_rate_2011": "SELECT round(100 * sum(literates) / sum(population - population_0_6), 2) FROM census_2011",
    "sex_ratio_2011": "SELECT round(1000 * sum(females) / sum(males)) FROM census_2011",
}


@lru_cache(maxsize=None)
def reference(metric: str) -> dict[str, Any] | None:
    """{label, value, kind}: the all-India figure when it can be computed, otherwise the median state."""
    if metric in NATIONAL_SQL:
        v = db().query(NATIONAL_SQL[metric]).rows[0][0]
        if v is not None:
            return {"label": "India", "value": v, "kind": "india"}
    vals = sorted(v for v, _ in metric_values(metric).values())
    if not vals:
        return None
    n = len(vals)
    med = vals[n // 2] if n % 2 else round((vals[n // 2 - 1] + vals[n // 2]) / 2, 2)
    return {"label": "Median state", "value": med, "kind": "median"}


@lru_cache(maxsize=None)
def metric_values(metric: str) -> dict[str, tuple[Any, str]]:
    """{state_id: (value, period)} for every state with data. Cached: the data never changes while running."""
    m = METRICS[metric]
    res = db().query(m["sql"], max_rows=100)
    return {r[0]: (r[1], r[2]) for r in res.rows if r[0] and r[1] is not None}


def rank_of(metric: str, sid: str) -> tuple[int, int]:
    """(rank, out of) with 1 = highest value."""
    vals = metric_values(metric)
    v = vals[sid][0]
    return 1 + sum(1 for x, _ in vals.values() if x > v), len(vals)


def metric_notes(metric: str, missing_names: list[str]) -> str:
    note = f"No data for: {', '.join(missing_names)}." if missing_names else ""
    if metric.endswith("_2011") and missing_names:
        note += " Census 2011 uses 2011 boundaries: Telangana is inside Andhra Pradesh and Ladakh inside Jammu and Kashmir."
    if metric == "rainfall_mm" and missing_names:
        note += (" Rainfall is published per IMD subdivision; states spread over several subdivisions are not in this "
                 "metric. Use run_sql on the rainfall table.")
    return note.strip()


# ---------------------------------------------------------------- yearly series (for trends)
# Each SQL returns state_id, year (int, for sorting), period (text shown to people), value.
SERIES: dict[str, dict[str, Any]] = {
    "rice_production": {
        "label": "Rice production", "unit": "thousand tonnes", "tables": ["rice_production"],
        "sql": "SELECT state_id, start_year, crop_year, production_thousand_tonnes FROM rice_production "
               "WHERE state_id IN ({ids}) AND production_thousand_tonnes IS NOT NULL"},
    "rainfall_mm": {
        "label": "Annual rainfall (states covered by one IMD subdivision)", "unit": "mm", "tables": ["rainfall"],
        "sql": "SELECT state_id, year, CAST(year AS VARCHAR), rainfall_mm FROM rainfall_state "
               "WHERE state_id IN ({ids}) AND rainfall_mm IS NOT NULL"},
    "schools": {
        "label": "Number of schools", "unit": "schools", "tables": ["education"],
        "sql": "SELECT state_id, start_year, academic_year, schools FROM education WHERE state_id IN ({ids})"},
    "enrolment": {
        "label": "School enrolment", "unit": "students", "tables": ["education"],
        "sql": "SELECT state_id, start_year, academic_year, enrolment FROM education WHERE state_id IN ({ids})"},
    "teachers": {
        "label": "School teachers", "unit": "teachers", "tables": ["education"],
        "sql": "SELECT state_id, start_year, academic_year, teachers FROM education WHERE state_id IN ({ids})"},
    "students_per_teacher": {
        "label": "Students per teacher (derived: enrolment / teachers)", "unit": "students per teacher",
        "tables": ["education"],
        "sql": "SELECT state_id, start_year, academic_year, round(enrolment / NULLIF(teachers, 0), 1) FROM education "
               "WHERE state_id IN ({ids})"},
    "ptr_secondary": {
        "label": "Pupil-teacher ratio, secondary (official)", "unit": "pupils per teacher", "tables": ["education"],
        "sql": "SELECT state_id, start_year, academic_year, ptr_secondary FROM education WHERE state_id IN ({ids})"},
}


def series_points(series: str, ids: list[str], from_year: int = 0, to_year: int = 0) -> dict[str, list[dict]]:
    """{state_id: [{year, period, value}, ...]} sorted by year, only within the year range."""
    s = SERIES[series]
    res = db().query(s["sql"].format(ids=state_list_sql(ids)) + " ORDER BY 1, 2", max_rows=2000)
    out: dict[str, list[dict]] = {i: [] for i in ids}
    for sid, year, period, value in res.rows:
        if value is None or (from_year and year < from_year) or (to_year and year > to_year):
            continue
        out[sid].append({"year": int(year), "period": period, "value": value})
    return out


def trend_summary(points: list[dict]) -> dict[str, Any]:
    """First, last, change, % change, yearly growth (CAGR), peak and lowest year, and the direction."""
    if not points:
        return {}
    first, last = points[0], points[-1]
    peak = max(points, key=lambda p: p["value"])
    low = min(points, key=lambda p: p["value"])
    out: dict[str, Any] = {"first": first, "last": last, "peak": peak, "lowest": low, "years": len(points)}
    if len(points) > 1:
        change = last["value"] - first["value"]
        out["change"] = round(change, 2)
        if first["value"]:
            pct = 100 * change / abs(first["value"])
            out["change_pct"] = round(pct, 1)
            out["direction"] = "flat" if abs(pct) < 2 else ("up" if pct > 0 else "down")
            span = last["year"] - first["year"]
            if span > 0 and first["value"] > 0 and last["value"] > 0:
                out["cagr_pct"] = round(100 * ((last["value"] / first["value"]) ** (1 / span) - 1), 2)
    return out


# India line for trend charts, only where it is on the same scale as a state (a ratio, not a total).
SERIES_NATIONAL_SQL = {
    "students_per_teacher": "SELECT start_year, academic_year, round(sum(enrolment) / sum(teachers), 1) FROM education "
                            "GROUP BY 1, 2 ORDER BY 1",
}
# For totals, each state's share of the sum of all states that year.
SERIES_TOTAL_SQL = {
    "rice_production": "SELECT start_year, sum(production_thousand_tonnes) FROM rice_production GROUP BY 1",
    "schools": "SELECT start_year, sum(schools) FROM education GROUP BY 1",
    "enrolment": "SELECT start_year, sum(enrolment) FROM education GROUP BY 1",
    "teachers": "SELECT start_year, sum(teachers) FROM education GROUP BY 1",
}


@lru_cache(maxsize=None)
def series_national(series: str) -> list[dict]:
    if series not in SERIES_NATIONAL_SQL:
        return []
    return [{"year": int(y), "period": p, "value": v} for y, p, v in db().query(SERIES_NATIONAL_SQL[series]).rows]


@lru_cache(maxsize=None)
def series_totals(series: str) -> dict[int, float]:
    if series not in SERIES_TOTAL_SQL:
        return {}
    return {int(y): v for y, v in db().query(SERIES_TOTAL_SQL[series]).rows if v}


# ---------------------------------------------------------------- how two metrics relate
def _ranks(xs: list[float]) -> list[float]:
    order = sorted(range(len(xs)), key=lambda i: xs[i])
    ranks = [0.0] * len(xs)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and xs[order[j + 1]] == xs[order[i]]:
            j += 1
        for k in range(i, j + 1):
            ranks[order[k]] = (i + j) / 2 + 1  # ties share the average rank
        i = j + 1
    return ranks


def pearson(xs: list[float], ys: list[float]) -> float | None:
    n = len(xs)
    if n < 3:
        return None
    mx, my = sum(xs) / n, sum(ys) / n
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys, strict=True))
    sxx = sum((x - mx) ** 2 for x in xs)
    syy = sum((y - my) ** 2 for y in ys)
    if not sxx or not syy:
        return None
    return sxy / (sxx * syy) ** 0.5


def strength(r: float | None) -> str:
    if r is None:
        return "cannot tell"
    a = abs(r)
    word = ("very weak" if a < 0.2 else "weak" if a < 0.4 else "moderate" if a < 0.6 else
            "strong" if a < 0.8 else "very strong")
    return word + ("" if a < 0.2 else " positive" if r > 0 else " negative")


def relate(metric_x: str, metric_y: str) -> dict[str, Any]:
    """States that have both numbers, with Pearson and Spearman correlation and a straight-line fit."""
    vx, vy = metric_values(metric_x), metric_values(metric_y)
    ids = sorted(set(vx) & set(vy))
    xs = [float(vx[i][0]) for i in ids]
    ys = [float(vy[i][0]) for i in ids]
    r = pearson(xs, ys)
    rho = pearson(_ranks(xs), _ranks(ys)) if len(ids) >= 3 else None
    fit = None
    if r is not None:
        n = len(xs)
        mx, my = sum(xs) / n, sum(ys) / n
        slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys, strict=True)) / sum((x - mx) ** 2 for x in xs)
        fit = {"slope": slope, "intercept": my - slope * mx}
    return {"ids": ids, "xs": xs, "ys": ys, "pearson_r": None if r is None else round(r, 3),
            "spearman_rho": None if rho is None else round(rho, 3), "fit": fit,
            "periods": (sorted({vx[i][1] for i in ids}), sorted({vy[i][1] for i in ids}))}
