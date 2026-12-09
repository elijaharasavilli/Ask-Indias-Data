# Literacy rate (Census of India)
Source: Census of India 2011, Primary Census Abstract.
A person aged 7 years and above who can both read and write with understanding in any language is treated as literate. Children aged 0 to 6 are treated as non-literate by definition. So the literacy rate is literates divided by the population aged 7 and above, times 100. In AID this is literacy_rate_pct in census_2011 (male_literacy_pct and female_literacy_pct for men and women).

# Sex ratio and child sex ratio
Source: Census of India 2011.
Sex ratio is the number of females per 1000 males in the population. Child sex ratio is the same measure for children aged 0 to 6 years. A value below 1000 means fewer females than males. In AID: sex_ratio and child_sex_ratio in census_2011.

# Census 2011 boundaries
Source: Census of India 2011.
The 2011 Census was taken before Telangana became a separate state (June 2014) and before Ladakh became a separate union territory (October 2019). So Census 2011 Andhra Pradesh includes present-day Telangana, and Jammu and Kashmir includes present-day Ladakh. Dadra and Nagar Haveli and Daman and Diu were separate union territories in 2011; they were merged in January 2020. AID adds the two together under one code (DH).

# Pupil-teacher ratio (PTR)
Source: UDISE+, Ministry of Education.
The pupil-teacher ratio is the average number of students per teacher at a level of school education. A lower PTR means each teacher has fewer students. UDISE+ reports PTR by the stages of the National Education Policy 2020: foundational (pre-primary to class 2), preparatory (classes 3 to 5), middle (classes 6 to 8) and secondary (classes 9 to 12). The Right of Children to Free and Compulsory Education Act, 2009 sets a PTR norm of 30:1 at primary level and 35:1 at upper primary level. In AID: ptr_foundational, ptr_preparatory, ptr_middle, ptr_secondary in the education table.

# UDISE+
Source: Ministry of Education.
UDISE+ (Unified District Information System for Education Plus) is the Ministry of Education's school data system. It collects data from schools across India every academic year, including number of schools, enrolment and teachers. An academic year such as 2024-25 runs roughly from April or June of the first year to March of the next. In AID: the education table, academic years 2021-22 to 2025-26.

# Gross enrolment ratio (GER)
Source: UDISE+, Ministry of Education.
Gross enrolment ratio is total enrolment at a level of education, regardless of age, as a percentage of the official age-group population for that level. GER can be above 100% because over-age and under-age students are counted. GER is not loaded in AID's database.

# Crop year (agricultural year)
Source: Ministry of Agriculture and Farmers' Welfare.
India's agricultural statistics use the agricultural year, July to June, written like 2019-20. It covers the kharif (monsoon) season and the following rabi (winter) season. In AID, rice_production has crop_year (for example 2019-20) and start_year (2019). Rice production is in thousand tonnes: 1,000 thousand tonnes = 1 million tonnes.

# Rainfall and IMD meteorological subdivisions
Source: India Meteorological Department (IMD).
IMD reports rainfall for 36 meteorological subdivisions, not for administrative states. Some subdivisions cover several states (for example Assam & Meghalaya; Haryana, Delhi & Chandigarh; Naga, Mani, Mizo & Tripura) and some states are split into several subdivisions (Uttar Pradesh into East and West UP; Andhra Pradesh into Coastal Andhra Pradesh and Rayalaseema; Karnataka into three). Rainfall is measured in millimetres (mm). Millimetres from different subdivisions must not be added together. In AID, the rainfall table is per subdivision per calendar year, and the rainfall_state view only includes states covered by exactly one subdivision.

# Government hospitals and beds
Source: National Health Profile, Central Bureau of Health Intelligence (CBHI), via the RBI Handbook.
The hospital_beds table counts government hospitals only, run by the central government, state governments and local bodies, as on 31 December 2022. Private hospitals and their beds are not included. Delhi and Chandigarh have no rural area, so their rural values are empty.

# Child vaccination coverage (NFHS-5)
Source: National Family Health Survey 2019-21 (NFHS-5), Ministry of Health and Family Welfare, via MoSPI Children in India 2025.
NFHS is a large household survey. The vaccination table gives the percentage of children aged 12 to 23 months who received each vaccine: hepatitis B, BCG (tuberculosis), Penta or DPT, polio and measles-containing vaccine (MCV/measles/MMR/MR). Because it is a survey, values are estimates for 2019-21, not counts.

# Projected population 2022 (NCRB)
Source: National Crime Records Bureau, Crime in India 2022.
The population_2022 table gives projected population in lakh persons (1 lakh = 100,000) for 2022, by state and union territory on current boundaries. It is an estimate used as a denominator for per-person rates, because the 2021 Census was not conducted on time. Example: beds per lakh people = govt_beds_total / population_lakh.

# Units used in AID
Rice production: thousand tonnes. Rainfall: millimetres per year. Population 2022: lakh persons. Census 2011: number of persons. Vaccination: percent of children aged 12-23 months. Literacy: percent of population aged 7 and above. PTR: students per teacher. 1 crore = 100 lakh = 10 million.

# What AID cannot answer
AID only has the tables listed. Data that is not available or not loaded: other crops (no wheat production, pulses, sugarcane or cotton); only rice production is loaded. It has government hospital beds but not private hospitals. Rainfall is by subdivision, not by district. Census data is from 2011 only. AID does not forecast the future; it only reports published data.
