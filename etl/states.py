"""Canonical Indian states/UTs and name matching.

Every source spells states differently ("TAMILNADU", "NCT OF DELHI", "A&N Islands",
"Andaman and Nicobar Islands"). We map every spelling to one ISO 3166-2:IN code,
so tables can be joined on state_id instead of on messy names.
"""
from __future__ import annotations

import re

# ISO 3166-2:IN code -> (official name, type)
STATES: dict[str, tuple[str, str]] = {
    "AN": ("Andaman and Nicobar Islands", "UT"),
    "AP": ("Andhra Pradesh", "State"),
    "AR": ("Arunachal Pradesh", "State"),
    "AS": ("Assam", "State"),
    "BR": ("Bihar", "State"),
    "CH": ("Chandigarh", "UT"),
    "CT": ("Chhattisgarh", "State"),
    "DH": ("Dadra and Nagar Haveli and Daman and Diu", "UT"),
    "DL": ("Delhi", "UT"),
    "GA": ("Goa", "State"),
    "GJ": ("Gujarat", "State"),
    "HP": ("Himachal Pradesh", "State"),
    "HR": ("Haryana", "State"),
    "JH": ("Jharkhand", "State"),
    "JK": ("Jammu and Kashmir", "UT"),
    "KA": ("Karnataka", "State"),
    "KL": ("Kerala", "State"),
    "LA": ("Ladakh", "UT"),
    "LD": ("Lakshadweep", "UT"),
    "MH": ("Maharashtra", "State"),
    "ML": ("Meghalaya", "State"),
    "MN": ("Manipur", "State"),
    "MP": ("Madhya Pradesh", "State"),
    "MZ": ("Mizoram", "State"),
    "NL": ("Nagaland", "State"),
    "OR": ("Odisha", "State"),
    "PB": ("Punjab", "State"),
    "PY": ("Puducherry", "UT"),
    "RJ": ("Rajasthan", "State"),
    "SK": ("Sikkim", "State"),
    "TG": ("Telangana", "State"),
    "TN": ("Tamil Nadu", "State"),
    "TR": ("Tripura", "State"),
    "UP": ("Uttar Pradesh", "State"),
    "UT": ("Uttarakhand", "State"),
    "WB": ("West Bengal", "State"),
}

# Extra spellings seen in the sources (already normalised by norm()).
ALIASES: dict[str, str] = {
    "TAMILNADU": "TN",
    "NCT OF DELHI": "DL",
    "A AND N ISLANDS": "AN",
    "ANDAMAN AND NICOBAR": "AN",
    "D AND N HAVELI AND DAMAN AND DIU": "DH",
    "DADRA AND NAGAR HAVELI": "DH",   # Census 2011 lists these two separately;
    "DAMAN AND DIU": "DH",            # both are part of today's merged UT.
    "ORISSA": "OR",
    "UTTARANCHAL": "UT",
    "PONDICHERRY": "PY",
    "CHHATISGARH": "CT",
    "JAMMU AND KASHMIR UT": "JK",
}

# Rows that are totals, not states.
ROLLUPS = {"ALL INDIA", "INDIA", "COUNTRY INDIA", "TOTAL"}


def norm(name: str) -> str:
    """Upper-case, '&' -> 'AND', drop '(UT)', '*', punctuation and extra spaces."""
    s = str(name).upper().replace("&", " AND ")
    s = re.sub(r"\(UT\)|\*", " ", s)
    s = re.sub(r"[^A-Z ]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


_LOOKUP = {norm(n): code for code, (n, _) in STATES.items()} | ALIASES


def is_rollup(name: str) -> bool:
    n = norm(name)
    return n in ROLLUPS or n.startswith("REGION")


def state_id(name: str) -> str:
    """Return the ISO code for any spelling. Raises if unknown, so bad data fails loudly."""
    n = norm(name)
    if n in _LOOKUP:
        return _LOOKUP[n]
    raise KeyError(f"Unknown state name: {name!r} (normalised: {n!r})")


# IMD meteorological subdivisions -> list of states they fall in.
# Rainfall is published per subdivision, not per state. A state gets a single
# "state rainfall" value only when it is covered by exactly one subdivision that
# covers no other state (one_to_one). Otherwise we keep subdivision-level values
# and never add or average mm across subdivisions.
SUBDIVISIONS: dict[str, list[str]] = {
    "Andaman & Nicobar Islands": ["AN"],
    "Arunachal Pradesh": ["AR"],
    "Assam & Meghalaya": ["AS", "ML"],
    "Naga Mani Mizo Tripura": ["NL", "MN", "MZ", "TR"],
    "Himalayan West Bengal & Sikkim": ["WB", "SK"],
    "Gangetic West Bengal": ["WB"],
    "Odisha": ["OR"],
    "Jharkhand": ["JH"],
    "Bihar": ["BR"],
    "East Uttar Pradesh": ["UP"],
    "West Uttar Pradesh": ["UP"],
    "Uttarakhand": ["UT"],
    "Haryana, Delhi & Chandigarh": ["HR", "DL", "CH"],
    "Punjab": ["PB"],
    "Himachal Pradesh": ["HP"],
    "Jammu & Kashmir": ["JK", "LA"],
    "West Rajasthan": ["RJ"],
    "East Rajasthan": ["RJ"],
    "West Madhya Pradesh": ["MP"],
    "East Madhya Pradesh": ["MP"],
    "Gujarat Region": ["GJ", "DH"],
    "Saurashtra & Kutch": ["GJ", "DH"],
    "Konkan & Goa": ["MH", "GA"],
    "Madhya Maharashtra": ["MH"],
    "Marathwada": ["MH"],
    "Vidarbha": ["MH"],
    "Chhattisgarh": ["CT"],
    "Coastal Andhra Pradesh": ["AP", "PY"],
    "Telangana": ["TG"],
    "Rayalseema": ["AP"],
    "Tamil Nadu": ["TN", "PY"],
    "Coastal Karnataka": ["KA"],
    "North Interior Karnataka": ["KA"],
    "South Interior Karnataka": ["KA"],
    "Kerala": ["KL"],
    "Lakshadweep": ["LD"],
}
SUBDIVISION_ALIASES = {
    "Naga, Mani, Mizo & Tripura": "Naga Mani Mizo Tripura",
    "Jammu & Kashmir*": "Jammu & Kashmir",
}


def one_to_one_state(subdivision: str) -> str | None:
    """State code if this subdivision is the only one covering a single state."""
    states = SUBDIVISIONS[subdivision]
    if len(states) != 1:
        return None
    s = states[0]
    covering = [sd for sd, sts in SUBDIVISIONS.items() if s in sts]
    return s if covering == [subdivision] else None
