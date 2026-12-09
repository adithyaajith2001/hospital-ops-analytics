"""Leakage and evaluation-design tests for the ML components."""
import json

import numpy as np
import pandas as pd
import pytest

from hospops import config
from hospops.ml.features import FEATURES, FORBIDDEN, prepare, time_split
from hospops.ml.forecast import FEATS, H, make_features
from hospops.ml.train import binary_metrics


def test_no_leakage_or_protected_features():
    assert not set(FEATURES) & FORBIDDEN


def test_time_split_has_gaps_and_no_overlap():
    d = pd.DataFrame({"discharge_date": pd.date_range("2023-01-01", "2026-12-01", freq="D")})
    sp = time_split(d)
    tr, va, te = (sp[k]["discharge_date"] for k in ("train", "valid", "test"))
    assert tr.max() < va.min() and va.max() < te.min()
    assert (va.min() - tr.max()).days >= config.READMIT_WINDOW_DAYS
    assert (te.min() - va.max()).days >= config.READMIT_WINDOW_DAYS


def test_reason_vocab_learned_on_train_only():
    tr = pd.DataFrame({"reason_desc": ["A (disorder)"] * 25 + ["B (disorder)"] * 3, "days_since_last_discharge": np.nan,
                       **{c: 0 for c in FEATURES if c not in ("service_line", "payer_group", "reason_group")}})
    _, vocab = prepare(tr)
    assert vocab == ["A"]
    te, _ = prepare(tr.assign(reason_desc="C (disorder)"), vocab)
    assert (te["reason_group"] == "Other").all()


def test_forecast_features_only_use_information_14_days_old():
    s = pd.Series(np.arange(100, dtype=float), index=pd.date_range("2024-01-01", periods=100))
    f = make_features(s).dropna()
    t = f.index[10]
    # every lag feature at day t must equal a value from day t-14 or earlier
    assert f.loc[t, "lag14"] == s[t - pd.Timedelta(days=14)]
    assert f.loc[t, "roll28_at_t14"] == s[t - pd.Timedelta(days=41): t - pd.Timedelta(days=14)].mean()
    assert all(int(c[3:]) >= H for c in FEATS if c.startswith("lag"))


def test_binary_metrics_known_values():
    y = np.array([1, 1, 0, 0, 0])
    p = np.array([0.9, 0.2, 0.8, 0.1, 0.0])
    m = binary_metrics(y, p, 0.5)
    assert (m["tp"], m["fp"], m["fn"], m["tn"]) == (1, 1, 1, 2)
    assert m["precision"] == 0.5 and m["recall"] == 0.5


@pytest.mark.skipif(not (config.REPORTS / "model_metrics.json").exists(), reason="train first")
def test_models_beat_baseline_on_test():
    m = json.loads((config.REPORTS / "model_metrics.json").read_text())
    r = m["long_stay"]
    chosen = r[r["chosen_model"]]["test"]
    base = r["baseline_service_line_rate"]["test"]
    assert chosen["pr_auc"] > base["pr_auc"] and chosen["roc_auc"] > base["roc_auc"]
    assert m["los"]["test"]["model_mae_days"] < m["los"]["test"]["baseline_mae_days"]
    f = json.loads((config.REPORTS / "forecast_metrics.json").read_text())["network_census"]
    assert f["model_mae"] <= f["baseline_mae"]
