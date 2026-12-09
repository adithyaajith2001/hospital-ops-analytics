# User acceptance scenarios (scripted with Streamlit AppTest on 9 Dec 2026; repeat live with the team acting as users before submission)

| ID | Persona & goal | Steps | Expected | Result |
|---|---|---|---|---|
| UAT-1 | Bed manager checks today's status | open app; read header; open Overview | pipeline 🟢 OK, data window to 2026-12-09, 50 quarantined; 10 KPI tiles each tagged OBSERVED/ESTIMATE/PREDICTION; changing service-line filter changes KPIs | Pass |
| UAT-2 | Bed manager looks for pressure | Demand tab; read pressure table; select `census::Oncology` forecast | lines ranked by pressure share; forecast shows back-test, baseline and shaded next 14 days; MAE caption visible | Pass |
| UAT-3 | Discharge planner builds today's list | Worklist tab; as-of 2026-12-01; capacity 10 | ≤10 rows, ranked by long-stay risk, each with band, predicted LOS and "why flagged" text; warning banner shown | Pass (5 in-house that night) |
| UAT-4 | Planner records reviews | set two rows to "Plan started", Save, reload page | status persists (data/review_status.csv) | Pass |
| UAT-5 | Manager tests a delay scenario | Demand tab; delayed share 0.15 → 0.30, delay 2 → 4 | simulated extra bed-days increase (+47 → +234; spells admitted in the last 180 days, all lines); network pressure days stay 0 (network capacity is large relative to the extra load); label SIMULATED | Pass |
| UAT-6 | Governance reviewer checks fairness | Model tab; switch to 30-day return model | baseline vs models table, threshold curve, calibration, subgroups (n<20 suppressed), errors by line, LOS confusion matrix, readmission-not-modelled note | Pass |
| UAT-7 | Analyst checks data quality | Data quality tab | quarantine reasons match INJECTED_FAULTS_expected.json; stage timings; raw manifest; simulated stream chart + latency | Pass |
| UAT-8 | Failure behaviour | point the app at an empty data folder (`HOSPOPS_DATA=/tmp/empty`) | friendly "Curated outputs missing… run run_all.py" message, no stack trace | Pass |
| UAT-9 | Drill-down | select a single hospital in the sidebar | all tabs restrict to that hospital (small numbers expected) | Pass |

Automated counterparts: `tests/test_integration.py` renders the whole app after an end-to-end run with Streamlit's
AppTest and asserts no exception; `tests/test_data_quality.py` checks UAT-7's numbers.
