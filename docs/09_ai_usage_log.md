# AI usage disclosure (handbook §6)

The team used Claude (Anthropic) as a coding and documentation assistant. Use was disclosed to the course
instructor, and every member reviewed, ran and can explain the components they own.

| Area | How AI was used | What we verified ourselves |
|---|---|---|
| Requirements, proposal | first drafts of user stories, FR/NFR table | mapped every acceptance criterion to a test or UAT step |
| Pipeline code | scaffolding for validation rules, spell stitching, census | ran on the data; checked quarantine counts against the injected-fault file; unit tests with hand-computed answers |
| Debugging | found the dynamic-partition-overwrite bug (stale 2017 partition) and the transfer-as-readmission issue | reproduced both, added a regression test and an invariant test |
| Model design | suggested baseline/model comparison, time split with gaps | checked unplanned readmission prevalence ourselves and changed the target; reported failed approach (initial readmission model with ROC-AUC 0.97 caused by transfers) |
| Tests | generated test skeletons | corrected one wrong expected value (LOS 2.875 d is "Short", not "Medium") |
| Documentation, report | drafting and structuring | every number re-checked against `reports/*.json` and `logs/run_manifest_latest.json` |

Failed or abandoned experiments (reported honestly):
1. First readmission model on un-stitched encounters: ROC-AUC 0.97 — invalid, driven by ICU transfers counted as
   readmissions and scheduled chemotherapy cycles.
2. Unplanned-readmission model: abandoned — 59 positives, 10 in test.
3. Fixed bed counts per service line: gave ~0% occupancy for a regional synthetic population; replaced with
   p95-based SIMULATED capacity.
4. Gradient boosting for long stay: slightly worse PR-AUC on test (0.437 vs 0.492) than logistic regression.

No personal, confidential or patient data was shared with any AI tool; only synthetic data and code.
