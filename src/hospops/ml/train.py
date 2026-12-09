"""Train and evaluate the decision-support models.

  1. Long-stay risk (LOS >= 7 days), scored at admission  (discharge-planning worklist)
     and 30-day return admission (secondary; mostly planned treatment cycles in Synthea).
     Unplanned readmission is checked but NOT modelled: too few positives to evaluate validly.
       baseline  : historical readmission rate of the stay's service line (train period)
       model A   : Spark MLlib logistic regression (scalable, interpretable, gives reason codes)
       model B   : scikit-learn HistGradientBoosting (non-linear comparison)
       selection : prefer the interpretable model unless B beats it by > 0.02 PR-AUC on VALID
  2. Length-of-stay band      (Short / Medium / Long) and LOS in days
       baseline  : most common band / median LOS of the service line (train)
       model     : HistGradientBoosting classifier / regressor
Final numbers are reported on the untouched TEST period only once.

Run: python -m hospops.ml.train
"""
from __future__ import annotations

import json
import sys

import joblib
import numpy as np
import pandas as pd
from pyspark.ml import Pipeline
from pyspark.ml.classification import LogisticRegression
from pyspark.ml.feature import OneHotEncoder, StandardScaler, StringIndexer, VectorAssembler
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import HistGradientBoostingClassifier, HistGradientBoostingRegressor
from sklearn.metrics import (average_precision_score, brier_score_loss, confusion_matrix, f1_score,
                             mean_absolute_error, precision_score, recall_score, roc_auc_score)
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import OrdinalEncoder

from .. import config
from ..spark_utils import get_logger, get_spark, write_json
from .features import AUDIT_COLUMNS, CATEGORICAL, FEATURES, FORBIDDEN, NUMERIC, prepare, time_split

log = get_logger("hospops.ml")
SEED = 8
FLAG_SHARE = 0.20   # discharge team can review ~20% of stays -> threshold set on VALID to flag top 20%


# ----------------------------------------------------------------------- metrics
def binary_metrics(y, p, thr) -> dict:
    y, p = np.asarray(y), np.asarray(p)
    flag = p >= thr
    tn, fp, fn, tp = confusion_matrix(y, flag, labels=[0, 1]).ravel()
    return {"n": int(len(y)), "positives": int(y.sum()), "prevalence": round(float(y.mean()), 4),
            "roc_auc": round(roc_auc_score(y, p), 4) if len(set(y)) > 1 else None,
            "pr_auc": round(average_precision_score(y, p), 4) if len(set(y)) > 1 else None,
            "brier": round(brier_score_loss(y, p), 4), "threshold": round(float(thr), 4),
            "flag_rate": round(float(flag.mean()), 4),
            "precision": round(precision_score(y, flag, zero_division=0), 4),
            "recall": round(recall_score(y, flag, zero_division=0), 4),
            "false_positive_rate": round(fp / max(fp + tn, 1), 4),
            "tp": int(tp), "fp": int(fp), "fn": int(fn), "tn": int(tn),
            "lift_at_flag": round(float(y[flag].mean() / y.mean()), 2) if flag.any() and y.mean() > 0 else None}


def calibration_table(y, p, bins=10) -> list[dict]:
    df = pd.DataFrame({"y": y, "p": p})
    df["bin"] = pd.qcut(df["p"].rank(method="first"), q=min(bins, len(df)), labels=False)
    g = df.groupby("bin").agg(mean_pred=("p", "mean"), observed=("y", "mean"), n=("y", "size")).reset_index()
    return g.round(4).to_dict("records")


def subgroup_table(df, y, p, thr) -> list[dict]:
    rows = []
    for col in AUDIT_COLUMNS:
        for val, idx in df.groupby(col).groups.items():
            yy, pp = np.asarray(y)[df.index.get_indexer(idx)], np.asarray(p)[df.index.get_indexer(idx)]
            if len(yy) < 20:
                rows.append({"attribute": col, "group": val, "n": int(len(yy)), "note": "n<20, not reported"})
                continue
            m = binary_metrics(yy, pp, thr)
            rows.append({"attribute": col, "group": val, "n": m["n"], "prevalence": m["prevalence"],
                         "roc_auc": m["roc_auc"], "recall": m["recall"], "precision": m["precision"],
                         "flag_rate": m["flag_rate"], "mean_pred": round(float(pp.mean()), 4)})
    return rows


# ---------------------------------------------------------------- spark logistic
def spark_lr_pipeline():
    idx = [StringIndexer(inputCol=c, outputCol=f"{c}_idx", handleInvalid="keep") for c in CATEGORICAL]
    ohe = OneHotEncoder(inputCols=[f"{c}_idx" for c in CATEGORICAL], outputCols=[f"{c}_ohe" for c in CATEGORICAL],
                        handleInvalid="keep")
    asm = VectorAssembler(inputCols=NUMERIC + [f"{c}_ohe" for c in CATEGORICAL], outputCol="raw_features")
    sc = StandardScaler(inputCol="raw_features", outputCol="features", withMean=True, withStd=True)
    lr = LogisticRegression(labelCol="label", featuresCol="features", maxIter=200, regParam=0.01,
                            elasticNetParam=0.0)
    return Pipeline(stages=idx + [ohe, asm, sc, lr])


def feature_names(model, sdf) -> list[str]:
    """Recover one-hot feature names from Spark ML attribute metadata (for reason codes)."""
    out = model.transform(sdf.limit(1))
    attrs = out.schema["raw_features"].metadata["ml_attr"]["attrs"]
    names = sorted([a for group in attrs.values() for a in group], key=lambda a: a["idx"])
    return [a["name"] for a in names]


def reason_codes(model, sdf, names, top=3) -> pd.DataFrame:
    """Per-stay top positive contributions = coef * standardised value (LR is additive on log-odds)."""
    coef = np.array(model.stages[-1].coefficients.toArray())
    scored = model.transform(sdf).select("encounter_id", "features").toPandas()
    X = np.vstack(scored["features"].apply(lambda v: v.toArray()).values)
    contrib = X * coef
    readable = [pretty(n) for n in names]
    codes = []
    for row in contrib:
        order = np.argsort(-row)[:top]
        codes.append("; ".join(readable[i] for i in order if row[i] > 0.05) or "No strong single driver")
    return pd.DataFrame({"encounter_id": scored["encounter_id"], "reason_codes": codes})


def pretty(name: str) -> str:
    m = {"prior_ip_365d": "Inpatient stays in past year", "prior_ed_365d": "ED visits in past year",
         "prior_ip_ever": "Many previous admissions", "days_since_last_discharge": "Long gap since last discharge",
         "active_conditions": "Many active chronic conditions", "via_ed": "Admitted via ED", "age": "Older age",
         "admit_dow": "Admission weekday", "hx_chf": "Heart failure history", "hx_diabetes": "Diabetes history",
         "hx_ckd": "Chronic kidney disease", "hx_copd": "COPD history", "hx_hypertension": "Hypertension",
         "hx_cancer": "Cancer history", "hx_ihd": "Ischaemic heart disease", "hx_substance": "Substance use history"}
    if name in m:
        return m[name]
    for c in CATEGORICAL:
        if name.startswith(f"{c}_ohe_"):
            return f"{c.replace('_', ' ').title()}: {name[len(c) + 5:]}"
    return name


def binary_task(spark, stays, label_col, pre, to_spark):
    """Baseline vs Spark MLlib LR vs gradient boosting for one binary label (split by discharge date)."""
    lab = stays[stays[label_col].notna()].copy()
    lab["label"] = lab[label_col].astype(int)
    sp = time_split(lab)
    tr, va, te = (sp[k].reset_index(drop=True) for k in ("train", "valid", "test"))
    rate = tr.groupby("service_line")["label"].mean()
    base = lambda d: d["service_line"].map(rate).fillna(tr["label"].mean()).values
    lr_model = spark_lr_pipeline().fit(to_spark(tr))
    prob = lambda d: np.array(lr_model.transform(to_spark(d)).select("encounter_id", "probability")
                              .toPandas().set_index("encounter_id").loc[d["encounter_id"], "probability"]
                              .apply(lambda v: float(v[1])).values)
    hgb = make_pipeline(pre, HistGradientBoostingClassifier(max_iter=300, learning_rate=0.05, max_leaf_nodes=15,
                                                            l2_regularization=1.0, categorical_features=[0, 1, 2],
                                                            random_state=SEED))
    hgb.fit(tr[FEATURES], tr["label"])
    hgbp = lambda d: hgb.predict_proba(d[FEATURES])[:, 1]
    scorers = {"baseline_service_line_rate": base, "spark_logistic_regression": prob, "gradient_boosting": hgbp}
    res, thr = {"label": label_col, "n": {"train": len(tr), "valid": len(va), "test": len(te)},
                "prevalence_train": round(float(tr["label"].mean()), 4)}, {}
    for name, f in scorers.items():
        pv = f(va)
        thr[name] = float(np.quantile(pv, 1 - FLAG_SHARE))   # threshold fixed on VALID
        res[name] = {"valid": binary_metrics(va["label"], pv, thr[name])}
    gain = res["gradient_boosting"]["valid"]["pr_auc"] - res["spark_logistic_regression"]["valid"]["pr_auc"]
    chosen = "gradient_boosting" if gain > 0.02 else "spark_logistic_regression"
    for name, f in scorers.items():
        res[name]["test"] = binary_metrics(te["label"], f(te), thr[name])   # reported once, untouched
    pt = scorers[chosen](te)
    t = thr[chosen]
    res["chosen_model"] = chosen
    res["selection_rule"] = "Prefer interpretable Spark LR unless gradient boosting beats it by >0.02 PR-AUC on validation"
    res["calibration_test"] = calibration_table(te["label"].values, pt)
    res["subgroups_test"] = subgroup_table(te, te["label"].values, pt, t)
    res["threshold_curve_test"] = [
        {"flag_share": s, **{k: v for k, v in binary_metrics(te["label"], pt, float(np.quantile(pt, 1 - s))).items()
                             if k in ("threshold", "precision", "recall", "false_positive_rate", "tp", "fp")}}
        for s in [0.05, 0.1, 0.15, 0.2, 0.3, 0.4, 0.5]]
    err = te.assign(p=pt, flag=pt >= t)
    err["error"] = np.select([err.flag & (err.label == 0), ~err.flag & (err.label == 1)],
                             ["false_positive", "false_negative"], "correct")
    res["error_by_service_line_test"] = (err.groupby(["service_line", "error"]).size().unstack(fill_value=0)
                                         .reset_index().to_dict("records"))
    fn, fp = err[err.error == "false_negative"], err[err.error == "false_positive"]
    res["error_profile"] = {
        "false_negatives": int(len(fn)), "false_positives": int(len(fp)),
        "fn_top_reasons": fn.reason_group.value_counts().head(5).to_dict(),
        "fp_top_reasons": fp.reason_group.value_counts().head(5).to_dict(),
        "fn_share_icu_in_spell": round(float(fn.icu_in_spell.mean()), 3) if len(fn) else None}
    names = feature_names(lr_model, to_spark(tr))
    res["lr_coefficients"] = sorted([{"feature": pretty(n), "coef": round(float(c), 4)} for n, c in
                                     zip(names, lr_model.stages[-1].coefficients.toArray())],
                                    key=lambda r: -abs(r["coef"]))[:20]
    from sklearn.inspection import permutation_importance
    pi = permutation_importance(hgb, va[FEATURES], va["label"], scoring="average_precision", n_repeats=5,
                                random_state=SEED)
    res["hgb_permutation_importance_valid"] = sorted(
        [{"feature": f, "importance": round(float(m), 4)} for f, m in zip(FEATURES, pi.importances_mean)],
        key=lambda r: -r["importance"])
    lr_model.write().overwrite().save(str(config.MODELS / f"{label_col}_spark_lr"))
    joblib.dump(hgb, config.MODELS / f"{label_col}_hgb.joblib")
    return res, {"lr": lr_model, "names": names, "score": scorers[chosen]}


# ------------------------------------------------------------------------- main
def run(spark=None) -> dict:
    own = spark is None
    spark = spark or get_spark("hospops-ml")
    config.MODELS.mkdir(parents=True, exist_ok=True)
    stays = pd.read_parquet(config.CURATED / "inpatient_stays")
    stays["discharge_date"] = pd.to_datetime(stays["discharge_date"])
    stays["admit_date"] = pd.to_datetime(stays["admit_date"])
    assert not (set(FEATURES) & FORBIDDEN), "leakage/protected column used as a feature"

    split_all = time_split(stays)
    _, vocab = prepare(split_all["train"])
    stays, _ = prepare(stays, vocab)
    split_all = time_split(stays)
    results = {"split": {k: {"n": int(len(v)), "from": str(v.discharge_date.min().date()) if len(v) else None,
                             "to": str(v.discharge_date.max().date()) if len(v) else None}
                         for k, v in split_all.items()},
               "features": FEATURES, "reason_vocab": vocab}

    # ------------------------------------------------ binary tasks
    pre = ColumnTransformer([("cat", OrdinalEncoder(handle_unknown="use_encoded_value", unknown_value=-1), CATEGORICAL),
                             ("num", "passthrough", NUMERIC)])
    cols = ["encounter_id", "label"] + FEATURES
    to_spark = lambda d: spark.createDataFrame(d[cols])
    results["unplanned_readmission_check"] = {
        "labelled": int(stays["readmit_30d"].notna().sum()), "positives": int(stays["readmit_30d"].sum()),
        "rate": round(float(stays["readmit_30d"].mean()), 4),
        "positives_in_test": int(time_split(stays)["test"]["readmit_30d"].sum()),
        "decision": "Not modelled: too few unplanned readmissions in the synthetic data for valid evaluation."}
    stays["long_stay"] = (stays["los_days"] >= 7).astype(int)
    tasks = {"long_stay": "long_stay", "return_30d": "readmit_any_30d"}
    fitted = {}
    for task, label_col in tasks.items():
        res, models = binary_task(spark, stays, label_col, pre, to_spark)
        results[task] = res
        fitted[task] = models
        log.info("%s chosen=%s test=%s", task, res["chosen_model"], res[res["chosen_model"]]["test"])
    lr_model, names = fitted["long_stay"]["lr"], fitted["long_stay"]["names"]

    # ------------------------------------------------ length of stay (all stays, split by admission date)
    los_sp = time_split(stays, "admit_date")
    ltr, lva, lte = los_sp["train"], los_sp["valid"], los_sp["test"]
    mode_band = ltr.groupby("service_line")["los_band"].agg(lambda s: s.mode()[0])
    med_los = ltr.groupby("service_line")["los_days"].median()
    band_clf = make_pipeline(pre, HistGradientBoostingClassifier(max_iter=300, learning_rate=0.05, max_leaf_nodes=15,
                                                                 categorical_features=[0, 1, 2], random_state=SEED))
    band_clf.fit(ltr[FEATURES], ltr["los_band"])
    los_reg = make_pipeline(pre, HistGradientBoostingRegressor(max_iter=300, learning_rate=0.05, loss="absolute_error",
                                                               categorical_features=[0, 1, 2], random_state=SEED))
    los_reg.fit(ltr[FEATURES], ltr["los_days"])
    labels = [b[2] for b in config.LOS_BANDS]
    los = {}
    for part, d in [("valid", lva), ("test", lte)]:
        yb = d["los_band"]
        pb_base = d["service_line"].map(mode_band).fillna(ltr["los_band"].mode()[0])
        pb = band_clf.predict(d[FEATURES])
        los[part] = {
            "n": int(len(d)),
            "baseline_macro_f1": round(f1_score(yb, pb_base, average="macro"), 4),
            "model_macro_f1": round(f1_score(yb, pb, average="macro"), 4),
            "model_f1_by_band": dict(zip(labels, np.round(f1_score(yb, pb, average=None, labels=labels), 4).tolist())),
            "confusion_model": confusion_matrix(yb, pb, labels=labels).tolist(),
            "baseline_mae_days": round(mean_absolute_error(d["los_days"], d["service_line"].map(med_los)
                                                           .fillna(ltr["los_days"].median())), 3),
            "model_mae_days": round(mean_absolute_error(d["los_days"], los_reg.predict(d[FEATURES])), 3)}
    los["labels"] = labels
    los["subgroups_test_mae"] = [
        {"attribute": c, "group": g, "n": int(len(x)),
         "mae_days": round(mean_absolute_error(x["los_days"], los_reg.predict(x[FEATURES])), 3)}
        for c in ["age_group", "gender", "race", "payer_group"] for g, x in lte.groupby(c) if len(x) >= 20]
    results["los"] = los
    joblib.dump({"band": band_clf, "reg": los_reg, "vocab": vocab}, config.MODELS / "los_models.joblib")

    # ------------------------------------------------ score every stay from VALID_START (worklist feed)
    feed = stays[stays["admit_date"] >= pd.Timestamp(config.VALID_START)].reset_index(drop=True).assign(label=0)
    feed_s = to_spark(feed)
    for task in tasks:
        f, res = fitted[task], results[task]
        feed[f"{task}_risk"] = f["score"](feed)
        thr = res[res["chosen_model"]]["test"]["threshold"]
        feed[f"{task}_band"] = np.select([feed[f"{task}_risk"] >= thr, feed[f"{task}_risk"] >= thr * 0.6],
                                         ["High", "Medium"], "Low")
    feed["pred_los_band"] = band_clf.predict(feed[FEATURES])
    feed["pred_los_days"] = np.round(los_reg.predict(feed[FEATURES]), 1)
    feed = feed.merge(reason_codes(lr_model, feed_s, names), on="encounter_id", how="left")
    keep = ["encounter_id", "patient_id", "hospital", "service_line", "reason_group", "admit_date", "discharge_date",
            "start_ts", "stop_ts", "age", "age_group", "gender", "payer_group", "prior_ip_365d", "prior_ed_365d",
            "active_conditions", "via_ed", "icu_in_spell", "los_days", "los_band", "long_stay", "readmit_any_30d",
            "planned_readmit", "readmit_30d", "long_stay_risk", "long_stay_band", "return_30d_risk", "return_30d_band",
            "pred_los_band", "pred_los_days", "reason_codes"]
    feed[keep].to_parquet(config.CURATED / "predictions.parquet", index=False)
    results["scored_rows"] = int(len(feed))

    write_json(config.REPORTS / "model_metrics.json", results)
    log.info("LOS test=%s", {k: v for k, v in los["test"].items() if "confusion" not in k})
    if own:
        spark.stop()
    return results


if __name__ == "__main__":
    run()
    sys.exit(0)
