# Governance: privacy, security, responsible AI, failure modes

## Privacy
* **Synthetic data only.** No real patient data is used, uploaded to AI tools, or committed.
* **Minimum necessary.** 5 of Synthea's 18 files; direct identifiers (names, SSN, licence, passport, address,
  coordinates, ZIP, income) dropped at the validated layer; birth date reduced to age at admission in curated data.
* **Pseudonymisation.** Patient and encounter IDs are salted SHA-256 (16 hex chars). Joins still work; the salt
  comes from `HOSPOPS_SALT` (secret store in production). Hashing is pseudonymisation, not anonymisation: with the
  salt, IDs are re-identifiable, so the salt is access-controlled.
* **Quarantine keeps raw IDs** so a data steward can trace bad rows; the folder is treated as restricted.
* **Retention (proposed).** raw 90 days, validated/curated 2 years, quarantine 30 days, logs 1 year; review-status
  file purged when the spell closes.
* **Sensitive attributes.** Race, ethnicity and gender are stored only for fairness audits and are never model inputs.

## Security
* Least-privilege file permissions (`hdfs dfs -chmod 750` on the cluster; OS permissions locally).
* App is local-only by default; a deployment would sit behind hospital SSO with role-based access (Bed Manager and
  discharge team see the worklist; others see aggregates only).
* No credentials in code; dependencies pinned in `requirements.txt`.
* The review-status file holds only hashed IDs and free-text notes; staff are told not to enter patient names.

## Responsible AI
* **Purpose limitation.** Scores prioritise *review*; they never decide discharge, treatment or eligibility.
  The worklist shows this warning above the table.
* **Transparency.** Interpretable Spark logistic regression chosen over gradient boosting (equal validation
  PR-AUC); every flag shows its top three drivers.
* **Human oversight.** Discharge team records a review status; capacity limits the list.
* **Fairness audit (test period, long-stay model).** ROC-AUC is similar for F 0.756 / M 0.751 and for black 0.778,
  asian 0.741, white 0.757. **Recall varies a lot by age** (18–44: 0.77; 45–64: 0.21; 80+: 0.17) and by payer
  (Private 0.52 vs Public 0.29). The cause is the service-line mix: the threshold mostly flags Behavioural Health
  spells (younger, private payer), and within other lines the model flags almost nobody. Consequence: older
  patients with long stays are under-flagged. Mitigation options in the roadmap: per-service-line thresholds or
  capacity quotas, and features with within-line signal. Groups with n < 20 are not reported.
* **Calibration** is good on test (deciles track the diagonal), so the risk numbers can be read as probabilities
  for this synthetic population.
* **No causal claims.** LOS patterns are associations; what-if outputs are scenario arithmetic.

## Failure modes and handling
| Failure | Detection | Handling |
|---|---|---|
| Missing required column | schema check on read | run stops with `SchemaError`; nothing overwritten |
| Unparseable timestamp, stop < start, unknown class, orphan patient, LOS > 365 d, duplicate ID | row rules | row quarantined with reason; run continues; counts in manifest |
| Missing reason | rule | kept, labelled "Unknown" |
| Transfers counted as readmissions | spell stitching | contiguous encounters merged (≤12 h gap) |
| Label window beyond data end | censoring rule | label null, excluded from training/evaluation |
| Stale partitions after rewrite | static overwrite + invariant test | test fails if pre-2018 data appears |
| Partially written stream file | atomic rename on write | Spark never reads half a file |
| Stage crash | `stage()` context manager | status `failed` + error in manifest, non-zero exit |
| Model drift | monitoring (runbook) | recalibrate / retrain |
| Misuse as a clinical tool | UI warnings, About tab, governance | training + access control |
