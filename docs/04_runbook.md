# Runbook

## Daily run (production-style, local)
| Step | Command | Expected | If it fails |
|---|---|---|---|
| 1 | `python run_all.py --skip-stream` | prints `Done.`; exit 0 | read the `STEP FAILED` line, then `logs/pipeline_YYYYMMDD.log` |
| 2 | check `logs/run_manifest_latest.json` | `"status": "ok"`, every stage `ok` | the failed stage has an `error` field |
| 3 | check DQ counts in the app (Data quality tab) | quarantine counts stable day-to-day | a jump means an upstream extract changed: inspect `data/quarantine/<table>/` |
| 4 | `streamlit run app/streamlit_app.py` | app shows green pipeline status | red status → do not use today's numbers; announce at bed meeting |

Re-run one stage after a fix (stages are idempotent and overwrite their outputs):
`PYTHONPATH=src python -m hospops.pipeline --stage validate|curate`, then `python -m hospops.ml.train` and
`python -m hospops.ml.forecast`.

## Common incidents
| Symptom | Likely cause | Action |
|---|---|---|
| `SchemaError: encounters: missing required columns` | source extract format changed | stop; compare header with `schemas.REQUIRED_COLUMNS`; never patch raw files |
| `FileNotFoundError: No raw file for 'patients'` | data not generated / wrong folder | `bash scripts/get_data.sh` or set `HOSPOPS_DATA` |
| Quarantine count jumps | upstream bug, duplicated extract | inspect quarantine Parquet (raw IDs kept), notify data owner |
| Old years reappear in curated output | dynamic partition overwrite | config sets `partitionOverwriteMode=static`; test `test_curated_stays_invariants` guards it |
| Java gateway / `JAVA_HOME` error | Java missing or wrong version | install OpenJDK 17 or 21; `java -version` |
| Spark out of memory | laptop memory | lower `spark.driver.memory` in `spark_utils.py` or sample fewer patients |
| App: "Curated outputs missing" | pipeline not run | `python run_all.py` |
| Stream replay never finishes | checkpoint from an old run | it deletes `data/stream_checkpoint` at start; delete manually if interrupted |

## Monitoring (what to watch)
* Row counts per stage and quarantine by reason (manifest) — alert on ±20% change.
* Data freshness: `data_end` in the manifest vs today.
* Model drift: monthly long-stay rate and mean predicted risk per service line; recalibrate if calibration error
  doubles or prevalence shifts by >5 points (it moved 22% → 28% between validation and test here).
* Forecast bias over the last 28 days (should stay within ±1 bed).

## Retraining
Quarterly, or on drift alert: move `TRAIN_END/VALID_*/TEST_START` forward in `config.py`, run train, compare against
the previous `reports/model_metrics.json`; promote only if test PR-AUC is not worse and subgroup recall gaps do not
widen. Keep the old model folder for rollback.

## Access and secrets
Set `HOSPOPS_SALT` from a secret store in any non-demo setting (the default salt is for synthetic data only). Never
commit `.env`, data or models (`.gitignore`).
