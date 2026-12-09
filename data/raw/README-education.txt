Education source: UDISE+ Dashboard, “Data Highlights:” section
Department of School Education & Literacy, Ministry of Education, Government of India
https://dashboard.udiseplus.gov.in/report2026/

Source API: POST https://api.udiseplus.gov.in/open-services/v1.1/kpi/edu-highlights
Content-Type: application/json
Example state request: {"yearId":12,"regionCode":"01","regionType":11,"valueType":1}
The JSON files under original/ are unmodified responses collected with that request shape.
The year master endpoint is https://api.udiseplus.gov.in/open-services/v1.1/acad-year-master/public.
No standalone official CSV/XLSX link or explicit dashboard dataset licence was verified.

udise-education-highlights-aid-extract.csv is a local field subset of the official responses, not a government-produced CSV. It preserves source field names. Order: yearId descending, regionCode ascending. It excludes the national total and empty API responses. Read regionCode as VARCHAR to preserve leading zeroes, then map from UDISE source codes to the geography of the other dataset; do not assume other portals use UDISE codes.

yearId = internal academic-year ID, not a Gregorian calendar year; look up yearDesc in the year master first.
regionName = source spelling; capitalization changes across releases, with newer uppercase and older title case.
regionType = source type 11 (state/UT).
regionCode = source state/UT code as text.
totSch = Total Number of Schools.
tenrF2Sec = Total Number of Enrolments (Foundational to Secondary).
ttch = Total Number of teachers.
foundation, preparatory, middle, secondary = pupil-teacher ratios by corresponding NEP education level.
Schools, enrolments and teachers are counts. Official stage PTR fields are not percentages. If computing a simple all-level enrolments/teachers or the inverse, label it as a derived aggregate, not as the official stage PTR.
