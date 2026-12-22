# Source files kept in this repository

These files are the **original, unmodified** downloads. They are stored here so that
the build and CI work even when government websites block automated downloads.

| File | Source | Licence / terms |
|---|---|---|
| `58T_111220250E85BAD71CD64324A6F4E28DD0A05129.XLSX` | RBI Handbook of Statistics on Indian States, Table 58 (rice production) | RBI website policy: material "may be reproduced accurately and without modification, subject to appropriate acknowledgement of the RBI as the source." |
| `102T_11122025C0C87B2909234302A1F4A52A9A42E4DF.XLSX` | RBI Handbook, Table 102 (sub-division-wise annual rainfall; IMD data) | Same RBI policy. |
| `17T_11122025EE6D7670D67644958960109D9F40FE68.XLSX` | RBI Handbook, Table 17 (government hospitals and beds; CBHI data) | Same RBI policy. |
| `3.23.xlsx` | MoSPI, *Children in India 2025*, Table 3.23 (NFHS-5 child vaccination) | Government of India statistical data dissemination (NDSAP / GSDD), reproduced with acknowledgement. |
| `udise-education-highlights-aid-extract.csv` | UDISE+ open API, Ministry of Education (field subset, names unchanged) | Reproduced with acknowledgement. |
| `AID-derived-NCRB-projected-population-2022.csv` | NCRB *Crime in India 2022*, projected population annexure (typed from the PDF) | Reproduced with acknowledgement. |

**Not stored here:** the Census 2011 Primary Census Abstract (`DDW_PCA0000_2011_Indiastatedist.xlsx`).
The Office of the Registrar General asks for permission before reproduction, so it is downloaded
from censusindia.gov.in by `scripts/download_data.py`.

`AID-derived-census-2011-state-counts.csv` is not that file. It holds only the 13 state-level totals AID
computes with (households, population, ages 0 to 6, literates, workers, by sex, plus rural population),
summed by AID from the Census 2011 PCA, one row per state. Source: Office of the Registrar General &
Census Commissioner, India. The census site refuses some servers (GitHub Actions, Render), so builds
there use these totals; with the original file present, the build reads the original. Made with
`python -m etl.build --export-census`.

Reproduction does not imply endorsement by RBI, MoSPI, the Ministry of Education, NCRB or the Office of the Registrar General.
