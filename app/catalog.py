"""What the agent knows about the data: tables, columns, units and join rules.

This text becomes part of the system prompt. Good descriptions here matter more
for accuracy than clever prompting: the model can only use what it is told.
"""
from __future__ import annotations

from app.db import SafeDB

TABLE_NOTES: dict[str, str] = {
    "states": "One row per current state/UT (36). state_id is the ISO 3166-2:IN code (AP, TG, TN, UP, DL...). "
              "Join every other table on state_id. Use state_name for display.",
    "rice_production": "Rice production per state per crop year, 2004-05 to 2024-25. Unit: THOUSAND tonnes. "
                       "crop_year is text like '2019-20'; start_year is its first year (2019). "
                       "Telangana (TG) only has values from 2010-11 onward.",
    "rainfall": "Actual annual rainfall in mm per IMD meteorological SUBDIVISION, calendar years 2000-2024. "
                "A subdivision may cover several states (states_covered, comma-separated) and a state may have several "
                "subdivisions (e.g. Uttar Pradesh = East UP + West UP; Andhra Pradesh = Coastal Andhra Pradesh + Rayalseema). "
                "state_id is filled only when the subdivision maps one-to-one to a state. NEVER add up mm values. "
                "To compare states use the view rainfall_state; for other states, show their subdivisions separately.",
    "rainfall_state": "View: rainfall_mm per state per year, ONLY for states covered by exactly one subdivision "
                      "(e.g. OR, BR, JH, PB, KL, TN, TG, CT, UT, HP, AR, LD, AN). Other states are not in this view.",
    "education": "UDISE+ school statistics per state per academic year ('2021-22' to '2025-26'; start_year = first year). "
                 "schools, enrolment (students, foundational to secondary) and teachers are counts. "
                 "ptr_* are official pupil-teacher ratios by stage (lower = more teachers per student). "
                 "Students per teacher overall can be derived as enrolment / teachers (label it as derived).",
    "hospital_beds": "GOVERNMENT hospitals and beds per state as on 31 Dec 2022 (as_of_year = 2022). "
                     "Use govt_beds_total for totals. Delhi and Chandigarh have no rural area (NULL rural values). "
                     "Private hospitals are NOT included.",
    "vaccination": "Child vaccination coverage (% of children aged 12-23 months) per state from NFHS-5 (2019-21).",
    "census_2011": "Census 2011 per state: population counts, literacy_rate_pct (literates / population aged 7+), "
                   "male/female literacy, sex_ratio (females per 1000 males), child_sex_ratio (0-6 years), workers. "
                   "2011 boundaries: AP includes present-day Telangana, JK includes Ladakh, so TG and LA have no rows. "
                   "Use it as a 2011 baseline, not as current population.",
    "population_2022": "Projected population in LAKH persons per state for 2022 (NCRB). Use as the denominator for "
                       "per-person rates in recent years, e.g. beds per lakh = govt_beds_total / population_lakh.",
    "sources": "Title, organisation, URL and units of each source table. Cite these in answers.",
}

RULES = """
Rules for correct answers:
- Always join on state_id and show state names from the states table.
- Respect units: rice is in thousand tonnes (divide by 1000 for million tonnes), rainfall in mm, population_2022 in lakh.
- Different tables use different periods (crop year, academic year, calendar year, 2011 census, 2022 snapshot).
  When combining them, say which period each number comes from. Never pretend they are the same year.
- Prefer per-person rates over raw totals when comparing states of different sizes.
- Correlation is not causation: describe relationships carefully.
- If the data cannot answer the question, say so plainly and suggest what it can answer.
"""


def schema_text(db: SafeDB) -> str:
    parts = []
    for t in db.tables():
        cols = ", ".join(f"{c} {ty}" for c, ty in db.columns(t))
        note = TABLE_NOTES.get(t, "")
        parts.append(f"TABLE {t}({cols})\n  -- {note}")
    return "\n".join(parts) + "\n" + RULES
