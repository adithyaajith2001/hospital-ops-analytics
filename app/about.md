### What this is
An **educational operational decision-support prototype** built by Team 8 for the Big Data Analytics
industry project (Project 8: Hospital Operations Analytics). It helps a **Bed Manager / Patient-Flow
Coordinator** answer two questions each morning:

1. Which service lines are heading for bed pressure in the next 14 days?
2. Which patients currently in a bed should the discharge team review first?

### What it is not
* **Not a clinical tool.** It makes no diagnosis, treatment or discharge decision. Scores rank cases
  for human review only.
* **Not validated on real patients.** All data is synthetic (Synthea). Patterns reflect Synthea's
  disease modules, not real hospital behaviour, so numbers must not be quoted as real-world evidence.
* **No causal claims.** "Associated with longer stays" means correlation in synthetic data.

### Labels used in the UI
| Label | Meaning |
|---|---|
| OBSERVED | computed directly from the (synthetic) records |
| ESTIMATE | derived using an explicit assumption (e.g. occupancy = census ÷ simulated capacity) |
| PREDICTION | output of a trained model, evaluated on a held-out time period |
| SIMULATED | does not exist in the source: capacity, injected faults, stream replay, what-if scenarios |

### Key limitations
* **Capacity is simulated.** Synthea has no bed data; capacity per line = p95 midnight census ÷ 0.9.
* **Census is a proxy.** Midnight census counts spells spanning a midnight; same-day stays are not counted.
* **Synthetic population is regional.** Spells are spread over many hospitals, so per-hospital counts are small;
  the dashboard defaults to the network view.
* **Unplanned readmission not modelled** (≈1.4% prevalence, about 10 positives in the test period).
  The 30-day *return* model includes planned treatment cycles and is a secondary signal for bed planning.
* **Planned-readmission rule is simplified** (same reason, oncology/transplant), not the full CMS algorithm.
* **History window:** Synthea exports 10 years, so look-back features before 2018 are incomplete; index stays start in 2018.
* **Subgroups:** some race groups have fewer than 20 test cases and are not reported.

### Privacy
Names, SSN, licence/passport, address, coordinates and income are dropped at the validated layer. Patient and
encounter IDs are salted SHA-256 hashes. Race/ethnicity/gender are kept only to audit model fairness, never as inputs.
