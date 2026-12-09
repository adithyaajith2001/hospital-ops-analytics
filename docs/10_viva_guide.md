# Viva preparation — anyone may be asked about any component

## Commands to know
```bash
python run_all.py                                     # whole build
PYTHONPATH=src python -m hospops.pipeline --stage curate
PYTHONPATH=src python -m hospops.ml.train
pytest -q                                             # 19 tests
bash syllabus_extras/mapreduce/run_local.sh           # MapReduce simulated with pipes
PYTHONPATH=src python syllabus_extras/hive/run_hive_sql.py
streamlit run app/streamlit_app.py
```

## Likely questions and short answers
**Why Parquet?** Columnar, compressed (340 MB CSV → 51 MB), keeps types, supports partition pruning: the curate
stage reads only `encounter_class=inpatient|emergency` folders.

**Why partition stays by admit_year?** Queries and retraining filter by time; old years can be skipped. Not by
patient (too many small files).

**What is a shuffle here?** `groupBy`, window `partitionBy(patient_id)` and non-broadcast joins move rows between
partitions by key. `spark.sql.shuffle.partitions=8` because data is small; AQE coalesces further.

**Where is a broadcast join and why?** organisations (1,151 rows) and payers (10 rows) and patients are joined to
spells with `F.broadcast` — the small table is copied to every executor, avoiding a shuffle of the big side.

**Show the DAG / plan.** `logs/stays_physical_plan.txt` (Window, BroadcastHashJoin, SortMergeJoin, Exchange).
Spark UI at http://localhost:4040 while a job runs.

**How do you prevent leakage?** (1) features only from before admission (range windows end at −1 s; conditions with
onset strictly before admission and not from this stay); (2) LOS/ICU-in-spell/discharge not features; (3) time split
by discharge date with 30-day gaps; (4) reason vocabulary learned on train only; (5) threshold fixed on validation;
(6) censored labels set to null. Forecast uses only lags ≥14 days.

**Why did you not predict readmission?** Unplanned 30-day readmission is 1.4% (59 cases, 10 in test). A recall of
"7 out of 10" would swing by 10 points with one patient — not a valid evaluation (handbook: model only if labels
support it).

**Why logistic regression over gradient boosting?** Equal on validation PR-AUC (0.396 vs 0.395); our rule prefers
the interpretable model unless boosting wins by >0.02; LR also gives reason codes. On test LR was better
(0.492 vs 0.437).

**Explain PR-AUC vs ROC-AUC.** ROC-AUC: ranking quality over all thresholds, insensitive to prevalence.
PR-AUC: precision vs recall, baseline equals prevalence (0.28) — more honest for an imbalanced worklist.

**What does calibration show?** Predicted vs observed rate per decile lies near the diagonal → a 40% score means
about 40% of such patients stay ≥7 days.

**Where does the model fail?** It mostly separates admission *types*: flags concentrate in Behavioural Health; within
Oncology ROC-AUC is 0.59 and within Behavioural Health 0.50. 113 false negatives, many lung-cancer and CHF stays;
80+ recall 0.17.

**What is spell stitching?** Window ordered by start; a new spell starts when an encounter begins >12 h after the
running max discharge; cumulative sum gives a spell number; group and aggregate.

**How is census computed?** `explode(sequence(admit_date, discharge_date − 1))` → one row per occupied midnight;
group by date and line. Test: bed-days equal total nights.

**What is simulated?** capacity, injected faults, stream replay, what-if. Labelled in UI and docs.

**MapReduce vs Spark?** MR writes to disk between map and reduce and needs a job per step; Spark keeps a DAG in memory.
Our MR job counts encounters (not spells — stitching needs ordered windows, awkward in MR), so its numbers differ
from Spark's by design.

**Hive: why MSCK REPAIR?** External table over partitioned folders: the metastore does not know about
`admit_year=…` folders until repaired.

**Pig and CSV with commas?** PigStorage splits on every comma, including inside quoted reasons; CSVExcelStorage or
Spark's CSV reader handles quotes.

**Structured Streaming terms.** micro-batch trigger (1 s), watermark (2 days: how late an event may arrive before
its window is finalised), output mode update, checkpoint for exactly-once bookkeeping, foreachBatch sink.

**Small modification they may ask for.** e.g. change the long-stay threshold to 10 days: edit `stays["los_days"] >= 7`
in `train.py` and `LOS_BANDS` in `config.py`, rerun train; or add a service-line rule in `pipeline.service_line()`
and its case in `test_service_line_rules`.
