"""14-day-ahead bed-demand (midnight census) forecast.

Direct forecasting: to predict census on day t we use ONLY values known on day
t-14 (lags 14, 21, 28 and a 28-day mean ending at t-14) plus calendar features.
So every prediction is a genuine 14-days-ahead forecast; no future leakage.

  baseline : seasonal naive, census(t) = census(t-14)  (same weekday two weeks ago)
  model    : gradient boosting regressor (Poisson loss, counts)
Split by date: train <= TRAIN_END, evaluate on TEST_START.. end.
Output: reports/forecast_metrics.json, curated/forecast.parquet (back-test + next 14 days).

Run: python -m hospops.ml.forecast
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.metrics import mean_absolute_error

from .. import config
from ..spark_utils import get_logger, write_json

log = get_logger("hospops.forecast")
H = 14
LAGS = [14, 21, 28]
FEATS = [f"lag{l}" for l in LAGS] + ["roll28_at_t14", "dow", "month"]


def make_features(s: pd.Series) -> pd.DataFrame:
    df = pd.DataFrame({"y": s})
    for l in LAGS:
        df[f"lag{l}"] = s.shift(l)
    df["roll28_at_t14"] = s.shift(H).rolling(28).mean()
    df["dow"] = df.index.dayofweek
    df["month"] = df.index.month
    return df


def wape(y, p) -> float:
    return float(np.abs(y - p).sum() / max(np.abs(y).sum(), 1e-9))


def forecast_series(s: pd.Series, name: str) -> tuple[dict, pd.DataFrame]:
    s = s.asfreq("D").fillna(0)
    df = make_features(s).dropna()
    tr = df[df.index <= config.TRAIN_END]
    te = df[df.index >= config.TEST_START]
    m = HistGradientBoostingRegressor(loss="poisson", max_iter=300, learning_rate=0.05, random_state=8)
    m.fit(tr[FEATS], tr["y"])
    p_model = np.clip(m.predict(te[FEATS]), 0, None)
    p_base = te["lag14"].values
    metrics = {"series": name, "train_days": int(len(tr)), "test_days": int(len(te)),
               "test_from": str(te.index.min().date()), "test_to": str(te.index.max().date()),
               "mean_actual": round(float(te["y"].mean()), 3),
               "baseline_mae": round(mean_absolute_error(te["y"], p_base), 3),
               "model_mae": round(mean_absolute_error(te["y"], p_model), 3),
               "baseline_wape": round(wape(te["y"].values, p_base), 4),
               "model_wape": round(wape(te["y"].values, p_model), 4),
               "model_bias": round(float((p_model - te["y"]).mean()), 3)}
    back = pd.DataFrame({"date": te.index, "actual": te["y"].values, "baseline_forecast": p_base,
                         "model_forecast": np.round(p_model, 2), "kind": "back-test", "series": name})
    # next 14 days after the last observed day: all needed lags already exist
    last = s.index.max()
    fut_idx = pd.date_range(last + pd.Timedelta(days=1), periods=H, freq="D")
    ext = pd.concat([s, pd.Series(np.nan, index=fut_idx)])
    fdf = make_features(ext).loc[fut_idx]
    fut = pd.DataFrame({"date": fut_idx, "actual": np.nan, "baseline_forecast": fdf["lag14"].values,
                        "model_forecast": np.round(np.clip(m.predict(fdf[FEATS]), 0, None), 2),
                        "kind": "forecast", "series": name})
    return metrics, pd.concat([back, fut], ignore_index=True)


def run() -> dict:
    daily = pd.read_parquet(config.CURATED / "daily_hospital")
    daily["date"] = pd.to_datetime(daily["date"])
    daily = daily.set_index("date").sort_index()
    by_line = pd.read_parquet(config.CURATED / "daily_census")
    by_line["date"] = pd.to_datetime(by_line["date"])
    # last day is partial (encounters still open at the generation date) -> drop it
    daily = daily.iloc[:-1]
    out, frames = {}, []
    for col in ["census", "admissions"]:
        met, fr = forecast_series(daily[col].astype(float), f"network_{col}")
        out[f"network_{col}"] = met
        frames.append(fr)
    for line, g in by_line.groupby("service_line"):
        s = g.set_index("date").sort_index()["census"].astype(float).iloc[:-1]
        met, fr = forecast_series(s, f"census::{line}")
        out[f"census::{line}"] = met
        frames.append(fr)
    pd.concat(frames).to_parquet(config.CURATED / "forecast.parquet", index=False)
    write_json(config.REPORTS / "forecast_metrics.json", out)
    log.info("forecast network census: %s", out["network_census"])
    return out


if __name__ == "__main__":
    run()
