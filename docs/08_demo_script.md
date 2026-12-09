# Demo video script (target 7 minutes; every member speaks)

Record the screen at 1440p, app already running, terminal ready. Keep the face-cam small. Speak to the Bed Manager.

| Time | Speaker | Show | Say (key points) |
|---|---|---|---|
| 0:00–0:40 | Teena | title slide → About tab | Problem: bed pressure found too late, long stays planned too late. User: Bed Manager. Decision: escalate lines, prioritise discharge planning. Synthetic Synthea data, not a clinical tool. |
| 0:40–1:40 | Piush | terminal: `python run_all.py --skip-stream`; then `logs/run_manifest_latest.json` | Raw → validated → curated. 340 MB, 791k encounters. 50 injected bad rows quarantined by reason. Transfers stitched: 12,453 encounters → 4,282 spells. Static partition overwrite bug we found and fixed. |
| 1:40–2:20 | Piush | `logs/stays_physical_plan.txt`; `syllabus_extras/hdfs/hdfs_load.sh` | Spark plan: window, broadcast hash join, explode. How the same job runs on YARN with HDFS. |
| 2:20–3:20 | Angel | Overview → Demand tab | KPI tiles and their tags. Pressure table: Behavioural Health and Surgery lead. Forecast beats seasonal-naive (2.47 vs 2.64 beds). What-if: 15% of discharges +2 days → ~47 extra bed-days. |
| 3:20–4:00 | Angel | Data quality tab, stream panel | Streaming replay is simulated: files → Structured Streaming → 1-day windows, ~3 s local latency. |
| 4:00–5:20 | Adithya | Model performance tab | Why we did not model unplanned readmission (59 positives). Long-stay model: LR 0.75 ROC-AUC vs 0.65 baseline; chosen over boosting for interpretability. Calibration good. Honest failure: flags concentrate in Behavioural Health; 80+ recall 0.17. |
| 5:20–6:20 | Adithya → Angel | Worklist tab | Pick 2026-12-01, capacity 10, show "why flagged", set a review status, save. |
| 6:20–7:00 | Mansi | terminal: `pytest -q` (19 passed); governance doc | Unit, data-quality, ML-leakage and end-to-end tests; privacy (hashing, PII drop); roadmap: per-line thresholds, real bed data, pilot before any value claim. |

Checklist before recording: fresh `run_all.py`; browser zoom 90%; close notifications; rehearse once with a timer.
