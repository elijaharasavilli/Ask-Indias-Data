"""Download the official source files into data/raw/ (they are not stored in git).

    python scripts/download_data.py

Two files cannot be downloaded directly and are created separately:
- UDISE+ education: from the UDISE+ open API (see data/README-education.txt)
- NCRB 2022 population: typed from the NCRB annexure PDF
"""
import time
from pathlib import Path
from urllib.request import Request, urlopen

RAW = Path(__file__).resolve().parent.parent / "data" / "raw"
CENSUS_EXTRACT = "AID-derived-census-2011-state-counts.csv"  # state totals, made by: python -m etl.build --export-census
FILES = {
    "58T_111220250E85BAD71CD64324A6F4E28DD0A05129.XLSX": "https://rbidocs.rbi.org.in/rdocs/Publications/DOCs/58T_111220250E85BAD71CD64324A6F4E28DD0A05129.XLSX",
    "102T_11122025C0C87B2909234302A1F4A52A9A42E4DF.XLSX": "https://rbidocs.rbi.org.in/rdocs/Publications/DOCs/102T_11122025C0C87B2909234302A1F4A52A9A42E4DF.XLSX",
    "17T_11122025EE6D7670D67644958960109D9F40FE68.XLSX": "https://rbidocs.rbi.org.in/rdocs/Publications/DOCs/17T_11122025EE6D7670D67644958960109D9F40FE68.XLSX",
    "3.23.xlsx": "https://api.mospi.gov.in/api/esankhyiki/file/download/datacatalogue/Children%20in%20India/2025/3.23.xlsx",
    "DDW_PCA0000_2011_Indiastatedist.xlsx": "https://censusindia.gov.in/nada/index.php/catalog/6191/download/9268/DDW_PCA0000_2011_Indiastatedist.xlsx",
}

if __name__ == "__main__":
    RAW.mkdir(parents=True, exist_ok=True)
    for name, url in FILES.items():
        dest = RAW / name
        if dest.exists():
            print("have", name)
            continue
        print("downloading", name)
        for attempt in range(3):  # government sites are sometimes slow
            try:
                with urlopen(Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=90) as r:
                    dest.write_bytes(r.read())
                break
            except OSError as e:
                if attempt < 2:
                    time.sleep(5 * (attempt + 1))
                    continue
                if name.startswith("DDW_PCA") and (RAW / CENSUS_EXTRACT).exists():
                    # censusindia.gov.in refuses some servers (GitHub, Render): the build uses AID's extract
                    print(f"census site refused ({e}); using {CENSUS_EXTRACT}")
                    break
                raise SystemExit(f"Could not download {name}: {e}") from e
    print("Done. Now run: python -m etl.build")
