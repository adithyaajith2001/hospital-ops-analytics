"""Feature definitions and time-aware splits shared by training, scoring and tests.

All features are known AT ADMISSION (point-in-time). Length of stay, discharge
date and anything after admission are deliberately excluded so the worklist can
be produced on day 1 of a stay. Race and ethnicity are NOT model features; they
are kept only to audit subgroup performance. Gender is also audited, not used.
"""
from __future__ import annotations

import pandas as pd

from .. import config
from ..schemas import CHRONIC_FLAGS

NUMERIC = ["age", "prior_ip_365d", "prior_ed_365d", "prior_ip_ever", "days_since_last_discharge",
           "active_conditions", "via_ed", "admit_dow", *[f"hx_{k}" for k in CHRONIC_FLAGS]]
CATEGORICAL = ["service_line", "payer_group", "reason_group"]
FEATURES = NUMERIC + CATEGORICAL
AUDIT_COLUMNS = ["gender", "age_group", "race", "ethnicity", "payer_group", "service_line"]
FORBIDDEN = {"los_days", "los_band", "discharge_date", "stop_ts", "readmit_30d", "died_in_stay",
             "race", "ethnicity", "gender"}   # leakage or protected -> never a feature

NO_PRIOR_DAYS = 3650.0   # "no previous discharge in 10 years"
MIN_REASON_COUNT = 20


def prepare(df: pd.DataFrame, reason_vocab: list[str] | None = None) -> tuple[pd.DataFrame, list[str]]:
    """Clean features; group rare admission reasons (vocab learned on TRAIN only)."""
    df = df.copy()
    df["days_since_last_discharge"] = df["days_since_last_discharge"].fillna(NO_PRIOR_DAYS).clip(upper=NO_PRIOR_DAYS)
    short = df["reason_desc"].str.replace(r"\s*\((disorder|situation|finding|procedure)\)", "", regex=True).str.strip()
    if reason_vocab is None:
        vc = short.value_counts()
        reason_vocab = sorted(vc[vc >= MIN_REASON_COUNT].index.tolist())
    df["reason_group"] = short.where(short.isin(reason_vocab), "Other")
    for c in NUMERIC:
        df[c] = pd.to_numeric(df[c]).fillna(0).astype(float)
    return df, reason_vocab


def time_split(df: pd.DataFrame, date_col: str = "discharge_date") -> dict[str, pd.DataFrame]:
    """Train / valid / test by date with 30-day gaps so label windows never overlap a boundary."""
    d = pd.to_datetime(df[date_col])
    return {
        "train": df[d <= config.TRAIN_END],
        "valid": df[(d >= config.VALID_START) & (d <= config.VALID_END)],
        "test": df[d >= config.TEST_START],
    }
