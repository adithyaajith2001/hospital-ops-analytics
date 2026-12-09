# Compute and cost estimate, and roadmap

## Measured compute (this project, laptop: 2 vCPU, 8 GB RAM, Spark local[*])
| Job | Input | Wall time |
|---|---|---|
| Synthea generation (one-off) | 12,000 alive patients | ~18 min (3,000 patients: 3.6 min) |
| Ingest (manifest, SHA-256) | 340 MB CSV | 0.4 s |
| Validate | 791k encounters, 492k conditions | 30 s |
| Curate | spells, features, census, KPIs | 20 s |
| Train 3 tasks × 3 models | 4,282 spells | ~45 s |
| Forecast (9 series) | 3,200 days each | ~5 s |
| Stream replay | 240 events, 12 micro-batches | 15 s |
| Test suite | 19 tests incl. end-to-end | ~75 s |
Storage: raw 340 MB → validated Parquet 51 MB (≈6.6× smaller, columnar + Snappy) → curated 1 MB.

## Scaling estimate (assumption-based, not measured)
A 600-bed hospital produces roughly 30–40k admissions/year and ~10–20 million encounter/observation rows per year.
The same code on a small Spark cluster (e.g. 3 workers × 4 cores × 16 GB) would process a year of encounters in
minutes; cost is driven by cluster hours, so a daily 15-minute batch is a small fraction of a single always-on VM.
We deliberately give no currency figure: prices depend on the provider and region and we did not benchmark at that
scale. What we can say: the workload is batch, daily, and fits commodity hardware; streaming would add a small
always-on component.

## Business value: what we can and cannot claim
* Can claim: the tool surfaces which lines are trending to pressure 14 days ahead with lower error than the
  seasonal-naive rule (MAE 2.47 vs 2.64 beds), and a worklist that is ~1.7× more likely than random to contain
  long-stay patients at a 20% review rate.
* Scenario (SIMULATED): if 15% of discharges slip 2 days, the last six months would need ~47 extra bed-days in the
  selected lines. This shows the size of the lever, not a saving.
* Cannot claim: reduced LOS, avoided readmissions or money saved — that needs a controlled pilot (see roadmap).

## Roadmap
| Horizon | Item |
|---|---|
| Next | per-service-line thresholds / capacity quotas to fix the age and payer recall gap; within-line features (vital-sign trends, procedures) |
| Next | prediction intervals on the forecast; alerts by email/Teams when a line is forecast over 85% |
| Medium | real bed and ward data (capacity, closures), discharge destination, social-care waits |
| Medium | replace file replay with Kafka + HL7/FHIR admission events; incremental (Delta/Iceberg) tables |
| Medium | drift dashboard and automated quarterly retrain with model registry |
| Later | step-wedge pilot on wards to measure effect on LOS before any value claim; full CMS planned-readmission algorithm |
| Later | credentialed MIMIC-IV validation of the method on de-identified real data |
