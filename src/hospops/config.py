"""Central configuration for the Hospital Operations Analytics pipeline.

Every path and every business assumption lives here so that the pipeline,
the ML step, the tests and the Streamlit app all read the same values.
Assumptions marked SIMULATED are not observed in the data; the UI labels them.
"""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(os.environ.get("HOSPOPS_ROOT", Path(__file__).resolve().parents[2]))
DATA = Path(os.environ.get("HOSPOPS_DATA", ROOT / "data"))

RAW = DATA / "raw"                 # Synthea CSV exactly as generated (never modified)
VALIDATED = DATA / "validated"     # schema-checked, typed, de-duplicated, PII removed
CURATED = DATA / "curated"         # analytics-ready Parquet tables
QUARANTINE = DATA / "quarantine"   # rejected rows with a reason column
STREAM_IN = DATA / "stream_in"     # landing folder for the simulated stream replay
STREAM_OUT = CURATED / "stream_admissions_window"
LOGS = Path(os.environ.get("HOSPOPS_LOGS", ROOT / "logs"))
MODELS = Path(os.environ.get("HOSPOPS_MODELS", ROOT / "models"))
REPORTS = Path(os.environ.get("HOSPOPS_REPORTS", ROOT / "reports"))

# Source files used (minimum necessary: no claims, medications, observations etc.)
SOURCE_FILES = ["patients", "encounters", "conditions", "organizations", "payers"]

# Analysis window. Synthea exports 10 years of history (from ~Dec 2016), so index stays
# start in 2018 to give every stay a full 365-day look-back. Operations only
# needs recent years. Admissions before this date are used only as history
# for point-in-time features, never as index stays.
INDEX_START = "2018-01-01"

# Time-aware split for the readmission / LOS models (by DISCHARGE date for
# readmission so a label window never crosses a split boundary).
TRAIN_END = "2024-06-30"     # train: index discharge <= this date
VALID_START = "2024-08-01"   # 30-day gap after TRAIN_END prevents label leakage
VALID_END = "2025-06-30"
TEST_START = "2025-08-01"    # 30-day gap again
READMIT_WINDOW_DAYS = 30

# Length-of-stay bands (days). Chosen with the operations team persona:
# short stays need no discharge planning, long stays need it on day 1.
LOS_BANDS = [(0, 3, "Short (<3d)"), (3, 7, "Medium (3-6d)"), (7, 10_000, "Long (7d+)")]

# Pseudonymisation salt. In production this comes from a secret store; it is
# never committed. The default is only for the local synthetic demo.
HASH_SALT = os.environ.get("HOSPOPS_SALT", "local-demo-salt-not-secret")

# SIMULATED capacity. Synthea has no bed data, so capacity per service line is
# derived as ceil(p95 historical midnight census / CAPACITY_P95_TARGET), min 2 beds.
# i.e. "a unit sized so its 95th-percentile night runs at 90% full".
# Set ASSUMED_BEDS to a dict (service_line -> beds) to override with real numbers.
ASSUMED_BEDS = None
CAPACITY_P95_TARGET = 0.90
MIN_BEDS = 2
OCCUPANCY_ALERT = 0.85   # common operational pressure threshold (assumption)

# Discharge-planning worklist: contact capacity of the discharge team per day.
WORKLIST_CAPACITY = 10

SPARK_SHUFFLE_PARTITIONS = int(os.environ.get("HOSPOPS_SHUFFLE_PARTITIONS", "8"))


def ensure_dirs() -> None:
    for p in [RAW, VALIDATED, CURATED, QUARANTINE, STREAM_IN, LOGS, MODELS, REPORTS]:
        p.mkdir(parents=True, exist_ok=True)
