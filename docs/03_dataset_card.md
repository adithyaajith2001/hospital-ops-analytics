# Dataset card — Synthea synthetic EHR extract (Team 8 build)

| Field | Value |
|---|---|
| Name | Synthea synthetic patient records, CSV export v3 |
| Source | https://github.com/synthetichealth/synthea (MITRE), generator jar `master-branch-latest`, run 2026-12-09 |
| Licence / terms | Apache-2.0. Output is fully synthetic; no real person is represented. |
| Generation | `-s 2548 -cs 8 -p 12000 Massachusetts`, 10 years of history, 5 CSV files (see `scripts/get_data.sh`) |
| Size | 13,708 patients (12,000 alive + 1,708 deceased) · 791,117 encounters · 492,283 conditions · 1,151 organisations · 10 payers · 340 MB |
| Time coverage | records Dec 2016 – 9 Dec 2026; index inpatient spells 2 Jan 2018 – 8 Dec 2026 |
| Unit of analysis | hospital spell (one or more contiguous inpatient encounters); 4,282 spells for 2,297 patients in 128 organisations |
| Simulated additions | 60 deliberately broken encounter rows (file name contains INJECTED_FAULTS); bed capacity; stream replay |

## Files and fields used (minimum necessary)
| File | Fields kept | Dropped at validated layer |
|---|---|---|
| patients | Id→hashed, BIRTHDATE (→ age, then dropped in curated), DEATHDATE, GENDER, RACE, ETHNICITY | SSN, DRIVERS, PASSPORT, names, ADDRESS, CITY, COUNTY, ZIP, FIPS, LAT, LON, BIRTHPLACE, MARITAL, INCOME, HEALTHCARE_EXPENSES/COVERAGE |
| encounters | Id→hashed, START, STOP, PATIENT→hashed, ORGANIZATION, PAYER, ENCOUNTERCLASS, CODE, DESCRIPTION, REASONCODE, REASONDESCRIPTION | PROVIDER, costs |
| conditions | START, STOP, PATIENT→hashed, ENCOUNTER→hashed, CODE, DESCRIPTION | SYSTEM |
| organizations | Id, NAME, CITY | address, phone, revenue |
| payers | Id, NAME | financial fields |
Files not used: claims, medications, observations, procedures, immunisations, imaging etc. (not needed for the decision).

## Data dictionary — curated `inpatient_stays` (one row per spell)
| Column | Type | Meaning |
|---|---|---|
| encounter_id | string(16) | salted SHA-256 of the first encounter of the spell |
| patient_id | string(16) | salted SHA-256 patient token |
| hospital, hospital_city | string | admitting organisation (synthetic) |
| service_line | string | rule-based from encounter description + reason: Critical Care, Transplant, Behavioural Health, Oncology, Cardiology, Surgery, General Medicine |
| encounter_desc, reason_desc | string | SNOMED-CT descriptions of the first encounter; missing reason → "Unknown" |
| start_ts, stop_ts, admit_date, discharge_date | timestamp/date | spell start (first segment) and end (latest segment) |
| admit_year / month / dow / hour | int | calendar features (admit_year is the partition key) |
| age, age_group | int, string | age at admission; groups 0-17, 18-44, 45-64, 65-79, 80+ |
| gender, race, ethnicity | string | **audit only, never model inputs** |
| payer_group | string | Public (Medicare/Medicaid/Dual), Private, Uninsured, Unknown |
| via_ed | 0/1 | ED visit in the 24 h before admission |
| prior_ip_365d, prior_ed_365d | int | spells / ED visits in the 365 days strictly before admission |
| prior_ip_ever | int | earlier spells in the exported history |
| days_since_last_discharge | float | days since the previous spell ended (null if none) |
| active_conditions | int | distinct disorders with onset before the admission date and not resolved |
| hx_chf, hx_diabetes, hx_ckd, hx_copd, hx_hypertension, hx_cancer, hx_ihd, hx_substance | 0/1 | chronic-condition flags, point-in-time |
| n_segments, icu_in_spell | int, 0/1 | encounters merged; ICU segment during the spell (known only after admission → not a feature) |
| los_days, los_band | float, string | length of stay; Short <3 d, Medium 3–6 d, Long 7 d+ |
| died_in_stay | 0/1 | death date on/within a day of discharge |
| readmit_any_30d | 0/1/null | next spell starts ≤30 days after discharge; null if censored or died |
| planned_readmit | 0/1/null | the return is for the same reason in Oncology/Transplant (scheduled cycle) |
| readmit_30d | 0/1/null | unplanned 30-day readmission = any − planned |

Other curated tables: `daily_census` (date × service line: census, admissions, discharges, assumed_beds_SIMULATED,
occupancy_est), `daily_hospital` (network totals + ED visits), `kpi_monthly` (Spark SQL KPIs), `hospital_summary`,
`predictions.parquet` (scored spells from Aug 2024), `forecast.parquet` (back-test + 14 future days),
`stream_admissions_window` (SIMULATED stream output).

## Profiling summary
| Measure | Value |
|---|---|
| Inpatient encounters → spells | 12,453 → 4,282 (397 multi-segment spells; 42% of naive "readmissions" on the pilot sample were transfers) |
| LOS | mean 5.64 d, median 4.06 d, IQR 1.95–7.75 d, max 72.8 d |
| LOS bands | Short 1,505 · Medium 1,528 · Long 1,249 |
| Service lines | Behavioural Health 1,111 · Oncology 1,109 · Surgery 673 · Cardiology 433 · Critical Care 401 · General Medicine 387 · Transplant 168 |
| Age | mean 53.5, median 55 (0–108) |
| Gender | F 2,190 · M 2,092 |
| Race | white 3,516 · black 364 · asian 274 · hawaiian 69 · other 44 · native 15 |
| Payer group | Public 2,815 · Private 1,299 · Uninsured 168 |
| Admitted via ED / ICU during spell / died in stay | 4.6% / 13.8% / 2.7% |
| 30-day return / planned / unplanned | 10.1% / 8.7% / 1.4% (59 unplanned) |
| Missing reason (inpatient) | 0.02% (the injected rows); otherwise complete |
| Quarantined rows | 50 encounters (10 each: duplicate_id, stop_before_start, bad_start_ts, unknown_encounter_class, orphan_patient) |

## Bias and limitations
* **Synthetic realism.** Synthea generates care from rule-based disease modules. Pathways are more deterministic than
  real care (e.g. lung-cancer patients return in ~25-day cycles), so models look partly "learn the module".
  Results demonstrate method, not real-world performance.
* **Regional population, small units.** One synthetic Massachusetts population spread over 128 organisations; daily
  census per service line is 0–10 beds. A real hospital would have far higher volumes.
* **No bed, ward or discharge-destination data.** Capacity is simulated; census is a midnight proxy.
* **Representation.** Race mix follows Massachusetts census priors; groups with fewer than 20 test cases (hawaiian,
  native, other) cannot be evaluated reliably. 0–17 age group is small (13 test cases).
* **Exported history is 10 years.** Look-back features before 2018 are incomplete, so index stays start in 2018.
* **Some organisations are implausible admitting sites** (e.g. outpatient clinics), an artefact of Synthea's provider
  assignment. We kept them rather than invent a mapping.
* **Recent period.** Synthea simulates up to the generation date, so the last days are partial; forecasting drops the
  final day.
