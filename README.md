# Hospital Operations Analytics: Demand, Bed Occupancy and Discharge-Planning Risk

**Team 8 · Big Data Analytics Industry Project 8 (Hospital Operations Analytics) · MSc Data Science, Christ University**

Teena Tom (2548429) · Piush Kole (2548421) · Adithya Ajith (2548439) · Angel Biju (2548446) ·
Shruti Sivaramakrishnan (2548441) · Vora Mansi Ketanbhai (2548431)

A working decision-support application for a hospital network's **Bed Manager / Patient-Flow Coordinator**.
It turns synthetic electronic-health-record data into (1) a 14-day bed-demand forecast with service-line pressure
alerts and (2) a ranked discharge-planning worklist of in-house patients likely to stay 7+ days.

> **Educational prototype on synthetic data (Synthea). Not a clinical tool.** Scores rank cases for human
> review; they make no diagnosis, treatment or discharge decision.

![architecture](docs/img/architecture.png)

## Results at a glance (test period Aug 2025 – Dec 2026, never used for training or tuning)

| Component | Baseline | Our model | Notes |
|---|---|---|---|
| Long-stay risk (≥7 d), scored at admission | ROC-AUC 0.655 · PR-AUC 0.391 | **Spark MLlib LR: ROC-AUC 0.751 · PR-AUC 0.492** | prevalence 28%; flag ~20% → precision 0.49, recall 0.35 |
| 30-day return admission (secondary) | PR-AUC 0.179 | **LR: PR-AUC 0.272**, recall 0.76 | mostly planned treatment cycles |
| LOS in days | MAE 3.68 d | **GBM: MAE 3.00 d** | band macro-F1 0.541 vs 0.537 (no real gain) |
| 14-day-ahead network census | MAE 2.64 beds | **GBM: MAE 2.47 beds** | mean census 6.9 beds |
| Unplanned 30-day readmission | — | **not modelled** | 59 positives (1.4%), 10 in test: too few for valid evaluation |

Data engineering: 340 MB raw CSV, 791k encounters, 492k conditions → 12,453 inpatient encounters stitched into
**4,282 hospital spells** (397 multi-segment transfers merged). 50 of 60 injected faulty rows quarantined with the
correct reason; the other 10 were kept by design (missing reason → "Unknown"). Full pipeline runs in under a minute.

## Quick start

```bash
# 0. Requirements: Python 3.10+ and Java 17 or 21 (for Spark)
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# 1. Get the data (synthetic; ~15-20 min). Needs Java.
bash scripts/get_data.sh          # downloads Synthea, generates 12k patients into data/raw/

# 2. Build everything: faults -> pipeline -> models -> forecast -> stream replay  (~2 min)
python run_all.py

# 3. Open the app
streamlit run app/streamlit_app.py          # http://localhost:8501

# 4. Tests
pytest -m "not integration"                 # 18 fast tests (~20 s)
pytest -m integration                       # end-to-end raw fixture -> pipeline -> models -> UI (~1 min)
```

Re-run a single stage: `PYTHONPATH=src python -m hospops.pipeline --stage curate` (stages are idempotent).

## Repository layout

```
src/hospops/            pipeline.py (ingest, validate, curate), schemas.py, config.py, streaming.py
src/hospops/ml/         features.py, train.py (long-stay, 30-d return, LOS), forecast.py (14-day census)
app/                    streamlit_app.py, data_access.py, about.md
tests/                  test_transform.py, test_data_quality.py, test_ml.py, test_integration.py, fixtures/
scripts/                get_data.sh, inject_faults.py, draw_architecture.py
syllabus_extras/        hdfs/, mapreduce/ (runnable locally), hive/ (runs via Spark SQL), pig/
docs/                   proposal, business case + requirements, dataset card, runbook, governance,
                        cost + roadmap, UAT scenarios, demo script, AI-usage log, viva guide
reports/                model_metrics.json, forecast_metrics.json, stream_metrics.json, hive_kpis_output.txt
data/ logs/ models/     generated; git-ignored
```

## Where each handbook requirement is met

| Requirement | Evidence |
|---|---|
| Business case, ≥6 FR + ≥4 NFR, user stories, acceptance criteria | `docs/02_business_case_requirements.md` |
| Dataset card, data dictionary, bias, limitations | `docs/03_dataset_card.md` |
| Raw → validated → curated, schema checks, missing/duplicates, logs, failures | `src/hospops/pipeline.py`, `logs/run_manifest_latest.json`, `data/quarantine/` |
| Substantive Spark workload | spell stitching with window functions, range-window history features, non-equi join, broadcast joins, `explode(sequence())` census, Spark SQL KPIs, MLlib pipeline, Structured Streaming |
| ≥8 KPIs, ≥5 analytical questions, filters/drill-downs | `docs/02_…` §5, app tabs 1–3 |
| Model + baseline, valid split, metrics, error analysis | `src/hospops/ml/`, `reports/model_metrics.json`, app tab 5 |
| Frontend for a named user with data status, predictions, limitations | `app/streamlit_app.py` |
| Unit, data-quality, integration tests + UAT | `tests/`, `docs/07_uat_scenarios.md` |
| Architecture, runbook, privacy/security, failure modes, cost, roadmap | `docs/img/architecture.png`, `docs/04_runbook.md`, `docs/05_governance.md`, `docs/06_cost_roadmap.md` |
| Report, demo video, AI disclosure | `docs/Team8_Project_Report.pdf` (editable version: Claude doc), `docs/08_demo_script.md`, `docs/09_ai_usage_log.md` |

## Labels used everywhere
**OBSERVED** (from data) · **ESTIMATE** (derived with a stated assumption) · **PREDICTION** (model output, held-out
evaluated) · **SIMULATED** (does not exist in the source: capacity, injected faults, stream replay, what-if).

## Licence and data
Code: MIT. Data: generated locally with [Synthea](https://github.com/synthetichealth/synthea) (Apache-2.0); no real
patient data is used or committed. `data/` is git-ignored; regenerate it with `scripts/get_data.sh`.
