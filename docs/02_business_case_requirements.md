# Business case and requirements

## 1. Business case
**Target user.** The Bed Manager / Patient-Flow Coordinator of a regional hospital network, supported by a
discharge-planning team (nurses, social workers) that can review about 10 cases a day.

**Pain point.** Bed pressure is usually discovered on the day it happens. Long stays are recognised late, so
discharge arrangements (transport, home care, step-down beds) start late and beds stay blocked. Readmission and
transfer records are mixed together, so reported "readmission" figures are unreliable.

**Current workflow (assumed, typical).** A morning bed meeting reviews yesterday's census from a spreadsheet;
ward staff nominate complex discharges from memory; there is no forward view of demand.

**Decision to improve.** (1) Which service lines need escalation (extra staffing, elective deferral, step-down
capacity) in the next 14 days. (2) Which in-house patients should enter discharge planning first.

**Scope.** Inpatient spells and ED visits; network and service-line level; 14-day horizon; synthetic data.
**Non-goals.** Clinical diagnosis or treatment advice; individual discharge decisions; staff rostering; real-time
integration with an EHR; financial ROI claims.

## 2. Stakeholders
| Stakeholder | Interest |
|---|---|
| Bed Manager (primary user) | early warning of pressure, prioritised list |
| Discharge-planning team | a manageable, explained worklist |
| Service-line managers | demand trends, LOS patterns for their line |
| Data protection officer | minimum necessary data, pseudonymisation, access control |
| Clinical governance | assurance that scores are not used as clinical decisions |
| Hospital IT / data engineering | a repeatable, monitored pipeline |

## 3. User stories
1. As a bed manager, I want to see the forecast midnight census for the next 14 days by service line, so that I can
   escalate before a unit is full.
2. As a bed manager, I want to see which service lines spent the most days above 85% occupancy, so that I can
   target capacity discussions.
3. As a discharge planner, I want a list of patients in a bed today ranked by likelihood of a long stay, limited to my
   team's capacity, so that I start the right plans first.
4. As a discharge planner, I want to see why a patient was flagged, so that I can judge whether the flag makes sense.
5. As a discharge planner, I want to record a review status, so that the team does not duplicate work.
6. As a service-line manager, I want to drill into LOS by admission reason, so that I understand which pathways drive
   long stays.
7. As an analyst, I want to see data freshness, quarantined rows and pipeline status, so that I know whether to trust
   today's numbers.
8. As a governance reviewer, I want subgroup performance and stated limitations, so that I can check the tool is not
   systematically worse for some groups.

## 4. Requirements
### Functional (FR)
| ID | Requirement | Acceptance criterion (measurable) | Verified by |
|---|---|---|---|
| FR1 | Ingest raw CSV and preserve it unchanged | raw files' SHA-256 after a run equals the manifest | `test_raw_is_preserved` |
| FR2 | Validate schema and rows; quarantine invalid rows with a reason | 100% of 50 injected invalid rows quarantined with the correct reason; missing required column stops the run | `test_injected_faults_all_caught`, `test_missing_required_column_fails_fast` |
| FR3 | Merge transfers into hospital spells | contiguous/overlapping encounters (≤12 h gap) form one spell | `test_stitch_spells_…` |
| FR4 | Compute daily midnight census, admissions, discharges by service line | census bed-days equal total nights of all stays; admissions equal spell count | `test_census_matches_stays` |
| FR5 | Provide ≥8 KPIs with filters by date, service line and hospital | 10 KPI tiles respond to filters | UAT-1 |
| FR6 | Score each spell at admission for long-stay risk with reason codes | every scored spell has risk, band and reason text | UAT-3, integration test |
| FR7 | Forecast 14-day-ahead census and compare with baseline | forecast table has 14 future days per series; back-test MAE shown | UAT-2 |
| FR8 | Show a worklist of in-house patients for an as-of date limited by capacity, with saved review status | list length ≤ capacity; status persists after reload | UAT-3, UAT-4 |
| FR9 | What-if discharge-delay simulation | changing sliders changes simulated bed-days | UAT-5 |
| FR10 | Show model evaluation incl. baseline, calibration, subgroups, errors | Model tab renders all five elements | UAT-6 |

### Non-functional (NFR)
| ID | Requirement | Acceptance criterion |
|---|---|---|
| NFR1 Performance | runs on a laptop (2 cores, 8 GB) | full pipeline < 5 min (measured 51 s on 340 MB) |
| NFR2 Reproducibility | one command rebuilds everything; pinned versions; fixed seeds | `python run_all.py` from raw reproduces metrics exactly |
| NFR3 Privacy | no direct identifiers past the raw layer; hashed IDs | test asserts no PII columns in curated tables, IDs are 16-char hashes |
| NFR4 Reliability | stage failures are logged and stop the run; stages idempotent | manifest records status per stage; re-running a stage gives identical output |
| NFR5 Transparency | every number labelled OBSERVED / ESTIMATE / PREDICTION / SIMULATED | visual check in UAT-1 |
| NFR6 Testability | automated tests for transforms, data quality, ML leakage, end-to-end | 19 tests pass |

## 5. KPIs and analytical questions
| # | KPI | Type | Definition |
|---|---|---|---|
| 1 | Admissions (spells), per day | OBSERVED | count of stitched spells by admission date |
| 2 | Average / median LOS | OBSERVED | (discharge − admission) in days |
| 3 | Long-stay rate | OBSERVED | share of spells ≥ 7 days |
| 4 | Bed-days (midnight census) | OBSERVED | spells present at midnight, summed |
| 5 | Occupancy estimate | ESTIMATE | census ÷ SIMULATED capacity |
| 6 | Pressure line-days | ESTIMATE | (date, service line) with occupancy ≥ 85% |
| 7 | 30-day return rate / unplanned readmission rate | OBSERVED | next spell within 30 days of discharge; unplanned excludes same-reason oncology/transplant cycles |
| 8 | Admitted via ED | OBSERVED | ED visit in the 24 h before admission |
| 9 | Forecast peak census, next 14 d | PREDICTION | max of GBM forecast |
| 10 | High long-stay-risk spells; precision/recall at capacity | PREDICTION | from the chosen model |

Analytical questions: Q1 pressure by day and line (Demand tab) · Q2 patterns associated with longer stays (LOS tab)
· Q3 model performance and failure modes (Model tab) · Q4 14-day demand (forecast) · Q5 discharge-delay what-if.
Drill-downs: hospital selector; service line → admission reasons; worklist → reason codes.
