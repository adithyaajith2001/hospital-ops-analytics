"""Read-only access to curated outputs for the Streamlit app (and the integration test).

The app never touches raw or validated data: only curated Parquet + JSON reports.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from hospops import config  # noqa: E402

REQUIRED = ["inpatient_stays", "daily_census", "daily_hospital", "kpi_monthly", "predictions.parquet",
            "forecast.parquet"]


class MissingDataError(RuntimeError):
    pass


def check_ready(curated: Path = None) -> list[str]:
    curated = curated or config.CURATED
    return [r for r in REQUIRED if not (curated / r).exists()]


def _json(path: Path) -> dict:
    return json.loads(path.read_text()) if path.exists() else {}


def load(curated: Path = None, reports: Path = None, logs: Path = None) -> dict:
    curated, reports, logs = curated or config.CURATED, reports or config.REPORTS, logs or config.LOGS
    missing = check_ready(curated)
    if missing:
        raise MissingDataError(f"Curated outputs missing: {missing}. Run `python run_all.py` first.")
    stays = pd.read_parquet(curated / "inpatient_stays")
    for c in ["admit_date", "discharge_date"]:
        stays[c] = pd.to_datetime(stays[c])
    census = pd.read_parquet(curated / "daily_census")
    census["date"] = pd.to_datetime(census["date"])
    daily = pd.read_parquet(curated / "daily_hospital")
    daily["date"] = pd.to_datetime(daily["date"])
    preds = pd.read_parquet(curated / "predictions.parquet")
    for c in ["admit_date", "discharge_date"]:
        preds[c] = pd.to_datetime(preds[c])
    fc = pd.read_parquet(curated / "forecast.parquet")
    fc["date"] = pd.to_datetime(fc["date"])
    stream = curated / "stream_admissions_window"
    return {
        "stays": stays, "census": census, "daily": daily.sort_values("date"), "preds": preds, "forecast": fc,
        "kpi_monthly": pd.read_parquet(curated / "kpi_monthly"),
        "hospitals": pd.read_parquet(curated / "hospital_summary") if (curated / "hospital_summary").exists() else None,
        "stream": pd.read_parquet(stream) if stream.exists() else None,
        "metrics": _json(reports / "model_metrics.json"),
        "forecast_metrics": _json(reports / "forecast_metrics.json"),
        "stream_metrics": _json(reports / "stream_metrics.json"),
        "manifest": _json(logs / "run_manifest_latest.json"),
    }


# ---------------------------------------------------------------- pure helpers (unit-tested)
def kpis(stays: pd.DataFrame, census: pd.DataFrame) -> dict:
    """The 8 business KPIs shown on the overview page, computed for the current filter."""
    nights = census.groupby("date")[["census", "assumed_beds_SIMULATED"]].sum()
    occ = (nights["census"] / nights["assumed_beds_SIMULATED"]).replace([np.inf], np.nan)
    days = max(len(nights), 1)
    return {
        "admissions": int(len(stays)),
        "admissions_per_day": round(len(stays) / days, 2),
        "alos_days": round(float(stays["los_days"].mean()), 2) if len(stays) else None,
        "median_los_days": round(float(stays["los_days"].median()), 2) if len(stays) else None,
        "long_stay_rate": round(float((stays["los_days"] >= 7).mean()), 4) if len(stays) else None,
        "avg_occupancy_est": round(float(occ.mean()), 3) if len(occ) else None,
        # line-days: a (date, service line) pair whose occupancy estimate is at/over the alert threshold
        "pressure_line_days": int(((census["census"] / census["assumed_beds_SIMULATED"]) >= config.OCCUPANCY_ALERT).sum()),
        "return_30d_rate": round(float(stays["readmit_any_30d"].mean()), 4) if stays["readmit_any_30d"].notna().any() else None,
        "unplanned_readmit_rate": round(float(stays["readmit_30d"].mean()), 4) if stays["readmit_30d"].notna().any() else None,
        "via_ed_rate": round(float(stays["via_ed"].mean()), 4) if len(stays) else None,
        "bed_days": int(census["census"].sum()),
    }


def in_house(preds: pd.DataFrame, as_of: pd.Timestamp) -> pd.DataFrame:
    """Patients occupying a bed at midnight on `as_of` (admitted on/before, discharged after)."""
    m = (preds["admit_date"] <= as_of) & (preds["discharge_date"] > as_of)
    out = preds[m].copy()
    out["day_of_stay"] = (as_of - out["admit_date"]).dt.days + 1
    return out


def simulate_discharge_delay(stays: pd.DataFrame, share: float, delay_days: int, seed: int = 8) -> pd.DataFrame:
    """SIMULATION: delay `share` of discharges by `delay_days`; return daily census before/after."""
    rng = np.random.default_rng(seed)
    s = stays[["admit_date", "discharge_date"]].copy()
    delayed = rng.random(len(s)) < share
    s["discharge_sim"] = s["discharge_date"] + pd.to_timedelta(np.where(delayed, delay_days, 0), unit="D")

    def census_of(stop_col):
        rows = []
        for a, d in zip(s["admit_date"], s[stop_col]):
            if d > a:
                rows.append(pd.date_range(a, d - pd.Timedelta(days=1), freq="D"))
        if not rows:
            return pd.Series(dtype=float)
        return pd.Series(1, index=np.concatenate(rows)).groupby(level=0).sum()

    base, sim = census_of("discharge_date"), census_of("discharge_sim")
    out = pd.DataFrame({"baseline_census": base, "simulated_census": sim}).fillna(0)
    out.index.name = "date"
    return out.reset_index()
