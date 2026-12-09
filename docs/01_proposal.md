# Proposal (approval gate) — Team 8, Project 8: Hospital Operations Analytics

## Business user and decision
* **User:** Bed Manager / Patient-Flow Coordinator of a regional hospital network (operations, not clinical staff).
* **Decision supported:** every morning, (a) which service lines will face bed pressure in the next 14 days, and
  (b) which in-house patients the discharge-planning team should review first, within a fixed daily capacity.

## Dataset
| Item | Detail |
|---|---|
| Source | Synthea synthetic patient generator, https://github.com/synthetichealth/synthea (handbook-suggested) |
| Licence / access | Apache-2.0, generated locally, no credentialing; MIMIC-IV not used (requires PhysioNet credentialed training) |
| Size | 13,708 patients; encounters 791,117 rows (264 MB); conditions 492,283 rows (71 MB); 340 MB total |
| Fields | patients (birth/death date, gender, race, ethnicity), encounters (start/stop, class, code, reason, hospital, payer), conditions (onset/resolution), organizations, payers |
| Time coverage | Dec 2016 – Dec 2026 exported (10-year history); index stays 2018–2026 |
| Feasibility | runs on a 2-core / 8 GB laptop; full pipeline < 1 min, models < 1 min |

## Business questions (5)
1. Which days and service lines face demand pressure?
2. Which operational patterns are associated with longer stays?
3. How well does the model identify long-stay patients, and where does it fail?
4. What bed demand should we expect over the next 14 days, by service line?
5. How much extra bed demand would a given level of discharge delay create (what-if)?

## Candidate KPIs (8+)
Admissions (spells) per day · average and median LOS · long-stay rate (≥7 d) · midnight census / bed-days ·
occupancy estimate (SIMULATED capacity) · pressure line-days (occupancy ≥ 85%) · 30-day return rate and unplanned
readmission rate · admitted-via-ED share · model precision/recall at capacity · forecast MAE.

## Pipeline, Spark workload, storage
raw CSV (preserved, SHA-256 manifest) → **validated** Parquet (typed, de-duplicated, PII removed, partitioned by
encounter class; bad rows to quarantine) → **curated** Parquet (spells, features, labels, daily census, KPIs).
Spark: window functions for spell stitching and look-back features, non-equi join for point-in-time conditions,
broadcast joins, `explode(sequence())` midnight census, Spark SQL KPIs, MLlib pipeline, Structured Streaming replay.

## ML / analytics approach
* Primary: long-stay risk (LOS ≥ 7 d) from features known at admission. Baseline = service-line historical rate;
  models = Spark MLlib logistic regression and gradient boosting.
* LOS in days and band; 14-day-ahead census forecast (baseline seasonal-naive).
* Readmission: modelled only if enough valid labels (decision recorded in results: it was not).

## Evaluation and leakage prevention
Time-based split by discharge date (train ≤ Jun 2024, valid Aug 2024–Jun 2025, test ≥ Aug 2025) with 30-day gaps;
threshold chosen on validation; test reported once. Features use only information before admission; conditions
recorded during the stay are excluded; label windows past the data end are censored; protected attributes are not
inputs.

## Privacy and simulated-data labelling
Synthetic data only. Names, SSN, licences, addresses, coordinates and income dropped at the validated layer; IDs
salted-hashed. Every value in the UI is tagged OBSERVED / ESTIMATE / PREDICTION / SIMULATED.

## Roles (from the team work split)
| Member | Role |
|---|---|
| Teena Tom | Business and data lead: business case, requirements, dataset card, MapReduce job |
| Piush Kole | Data engineer: ingestion, validation, Spark curation, HDFS/YARN, Spark optimisation |
| Adithya Ajith | ML lead: features, models, evaluation, Spark MLlib, Pig script |
| Angel Biju | Frontend and KPIs: Streamlit app, Spark SQL KPIs, streaming replay |
| Vora Mansi Ketanbhai | Quality and ops: tests, Hive, architecture, runbook, governance, README, demo |
| Shruti Sivaramakrishnan | Listed member |

## Risks and mitigations
| Risk | Mitigation |
|---|---|
| Synthetic data too clean to test DQ logic | inject 60 labelled faulty rows; test expected counts |
| Too few positive labels (readmission) | check prevalence first; switch to long-stay target, document decision |
| Leakage through transfers / future events | spell stitching, point-in-time features, gaps between splits |
| Small per-hospital volumes | network-level view by default, drill-down optional |
| Overclaiming business value | no ROI claims; scenario arithmetic only, labelled SIMULATED |
| Laptop limits | sampled population, Parquet, local[*] Spark, pinned versions |
