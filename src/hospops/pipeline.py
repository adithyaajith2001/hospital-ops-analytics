"""Raw -> validated -> curated pipeline (PySpark).

Run:  python -m hospops.pipeline            (all stages)
      python -m hospops.pipeline --stage curate   (re-run one stage; stages are idempotent)

Layers
  raw/        Synthea CSV, untouched. A manifest with row counts + SHA-256 proves it is preserved.
  validated/  typed, schema-checked, de-duplicated, pseudonymised Parquet. Bad rows -> quarantine/.
  curated/    analytics tables: inpatient_stays (features + labels), daily_census, daily_hospital,
              kpi_monthly, hospital_summary. Partitioned Parquet.
"""
from __future__ import annotations

import argparse
import glob
import hashlib
import sys
from datetime import datetime
from pathlib import Path

from pyspark.sql import DataFrame, SparkSession, Window
from pyspark.sql import functions as F

from . import config
from .schemas import (CHRONIC_FLAGS, ENCOUNTER_CLASSES, GENDERS, HOSPITAL_CLASSES,
                      MAX_PLAUSIBLE_LOS_DAYS, PII_COLUMNS, REQUIRED_COLUMNS)
from .spark_utils import get_logger, get_spark, stage, write_json

log = get_logger("hospops.pipeline")


class SchemaError(RuntimeError):
    """Raised when a raw file is missing required columns: the run must stop."""


# --------------------------------------------------------------------------- ingest
def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def raw_files(name: str, raw_dir: Path = None) -> list[str]:
    raw_dir = raw_dir or config.RAW
    files = sorted(glob.glob(str(raw_dir / f"{name}*.csv")))
    if not files:
        raise FileNotFoundError(f"No raw file for '{name}' in {raw_dir}. See README > Get the data.")
    return files


def read_raw(spark: SparkSession, name: str, raw_dir: Path = None) -> DataFrame:
    """Read every column as string and check required columns exist."""
    df = spark.read.option("header", True).option("inferSchema", False) \
        .option("mode", "PERMISSIVE").csv(raw_files(name, raw_dir))
    missing = [c for c in REQUIRED_COLUMNS[name] if c not in df.columns]
    if missing:
        raise SchemaError(f"{name}: missing required columns {missing}")
    return df


def ingest_manifest(raw_dir: Path = None) -> dict:
    raw_dir = raw_dir or config.RAW
    out = {}
    for name in config.SOURCE_FILES:
        for f in raw_files(name, raw_dir):
            p = Path(f)
            with open(p, "rb") as fh:
                rows = sum(1 for _ in fh) - 1
            out[p.name] = {"bytes": p.stat().st_size, "rows": rows, "sha256": sha256(p)}
    return out


# ------------------------------------------------------------------------- validate
def pseudonymise(col: str) -> F.Column:
    """Salted SHA-256, truncated. Same input -> same token, so joins still work."""
    return F.substring(F.sha2(F.concat(F.lit(config.HASH_SALT), F.col(col)), 256), 1, 16)


def to_ts(col: str) -> F.Column:
    # Synthea timestamps look like 2019-03-01T10:22:31Z; dates like 2019-03-01
    return F.coalesce(F.to_timestamp(F.col(col), "yyyy-MM-dd'T'HH:mm:ssX"),
                      F.to_timestamp(F.col(col), "yyyy-MM-dd"))


def validate_patients(df: DataFrame):
    df = df.drop(*[c for c in PII_COLUMNS if c in df.columns])
    typed = df.select(
        F.col("Id").alias("patient_raw"),
        F.to_date("BIRTHDATE").alias("birth_date"),
        F.to_date("DEATHDATE").alias("death_date"),
        F.lower(F.trim("RACE")).alias("race"),
        F.lower(F.trim("ETHNICITY")).alias("ethnicity"),
        F.upper(F.trim("GENDER")).alias("gender"),
        F.col("BIRTHDATE").alias("_birth_raw"),
    )
    reason = (F.when(F.col("patient_raw").isNull(), "missing_id")
              .when(F.col("birth_date").isNull(), "bad_birthdate")
              .when(~F.col("gender").isin(*GENDERS), "bad_gender"))
    typed = typed.withColumn("dq_reason", reason)
    bad = typed.filter(F.col("dq_reason").isNotNull())
    good = typed.filter(F.col("dq_reason").isNull())
    # duplicates on patient id: keep one, count the rest
    w = Window.partitionBy("patient_raw").orderBy("birth_date")
    good = good.withColumn("_rn", F.row_number().over(w))
    dups = good.filter("_rn > 1").withColumn("dq_reason", F.lit("duplicate_id"))
    good = good.filter("_rn = 1").drop("_rn", "dq_reason", "_birth_raw")
    good = good.withColumn("patient_id", pseudonymise("patient_raw"))
    return good, bad.unionByName(dups.drop("_rn"))


def validate_encounters(df: DataFrame, patient_ids: DataFrame):
    typed = df.select(
        F.col("Id").alias("encounter_raw"),
        to_ts("START").alias("start_ts"),
        to_ts("STOP").alias("stop_ts"),
        F.col("PATIENT").alias("patient_raw"),
        F.col("ORGANIZATION").alias("organization_id"),
        F.col("PAYER").alias("payer_id"),
        F.lower(F.trim("ENCOUNTERCLASS")).alias("encounter_class"),
        F.col("CODE").alias("encounter_code"),
        F.trim("DESCRIPTION").alias("encounter_desc"),
        F.col("REASONCODE").alias("reason_code"),
        F.coalesce(F.trim("REASONDESCRIPTION"), F.lit("Unknown")).alias("reason_desc"),
        F.col("START").alias("_start_raw"), F.col("STOP").alias("_stop_raw"),
    )
    los_days = (F.unix_timestamp("stop_ts") - F.unix_timestamp("start_ts")) / 86400.0
    typed = typed.join(patient_ids.select("patient_raw", F.lit(True).alias("_known")),
                       "patient_raw", "left")
    reason = (F.when(F.col("encounter_raw").isNull(), "missing_id")
              .when(F.col("start_ts").isNull(), "bad_start_ts")
              .when(F.col("stop_ts").isNull(), "missing_stop_ts")
              .when(F.col("stop_ts") < F.col("start_ts"), "stop_before_start")
              .when(~F.col("encounter_class").isin(*ENCOUNTER_CLASSES), "unknown_encounter_class")
              .when(F.col("_known").isNull(), "orphan_patient")
              .when(los_days > MAX_PLAUSIBLE_LOS_DAYS, "implausible_los"))
    typed = typed.withColumn("dq_reason", reason)
    bad = typed.filter(F.col("dq_reason").isNotNull())
    good = typed.filter(F.col("dq_reason").isNull())
    # exact duplicate transactions (same id) -> keep one
    w = Window.partitionBy("encounter_raw").orderBy("start_ts")
    good = good.withColumn("_rn", F.row_number().over(w))
    dups = good.filter("_rn > 1").withColumn("dq_reason", F.lit("duplicate_id"))
    good = (good.filter("_rn = 1")
            .drop("_rn", "dq_reason", "_known", "_start_raw", "_stop_raw")
            .withColumn("encounter_id", pseudonymise("encounter_raw"))
            .withColumn("patient_id", pseudonymise("patient_raw"))
            .drop("encounter_raw"))
    return good, bad.drop("_known").unionByName(dups.drop("_rn", "_known"))


def validate_conditions(df: DataFrame, patient_ids: DataFrame):
    typed = df.select(
        F.to_date("START").alias("cond_start"), F.to_date("STOP").alias("cond_stop"),
        F.col("PATIENT").alias("patient_raw"), F.col("ENCOUNTER").alias("encounter_raw"),
        F.col("CODE").alias("cond_code"), F.lower(F.col("DESCRIPTION")).alias("cond_desc"))
    typed = typed.join(patient_ids.select("patient_raw", F.lit(True).alias("_known")),
                       "patient_raw", "left")
    reason = (F.when(F.col("cond_start").isNull(), "bad_start")
              .when(F.col("_known").isNull(), "orphan_patient"))
    typed = typed.withColumn("dq_reason", reason).drop("_known")
    bad = typed.filter(F.col("dq_reason").isNotNull())
    good = (typed.filter(F.col("dq_reason").isNull()).dropDuplicates()
            .withColumn("patient_id", pseudonymise("patient_raw"))
            .withColumn("encounter_id", pseudonymise("encounter_raw"))
            .drop("dq_reason", "patient_raw", "encounter_raw"))
    return good, bad


def run_validate(spark: SparkSession, manifest: dict, raw_dir: Path = None,
                 out_dir: Path = None, q_dir: Path = None) -> dict:
    out_dir, q_dir = out_dir or config.VALIDATED, q_dir or config.QUARANTINE
    dq = {}
    pats_raw = read_raw(spark, "patients", raw_dir)
    pats, pats_bad = validate_patients(pats_raw)
    pats = pats.cache()
    enc, enc_bad = validate_encounters(read_raw(spark, "encounters", raw_dir), pats)
    cond, cond_bad = validate_conditions(read_raw(spark, "conditions", raw_dir), pats)

    orgs = read_raw(spark, "organizations", raw_dir).select(
        F.col("Id").alias("organization_id"), F.col("NAME").alias("hospital"), F.col("CITY").alias("hospital_city"))
    payers = read_raw(spark, "payers", raw_dir).select(F.col("Id").alias("payer_id"), F.col("NAME").alias("payer_name"))

    enc.write.mode("overwrite").partitionBy("encounter_class").parquet(str(out_dir / "encounters"))
    pats.drop("patient_raw").write.mode("overwrite").parquet(str(out_dir / "patients"))
    cond.write.mode("overwrite").parquet(str(out_dir / "conditions"))
    orgs.dropDuplicates(["organization_id"]).write.mode("overwrite").parquet(str(out_dir / "organizations"))
    payers.dropDuplicates(["payer_id"]).write.mode("overwrite").parquet(str(out_dir / "payers"))

    for name, raw_df, bad_df in [("patients", pats_raw, pats_bad), ("encounters", None, enc_bad),
                                 ("conditions", None, cond_bad)]:
        # quarantine keeps the raw ids so a data steward can trace the source row
        bad_df.write.mode("overwrite").parquet(str(q_dir / name))
        counts = {r["dq_reason"]: r["count"] for r in bad_df.groupBy("dq_reason").count().collect()}
        dq[name] = {"quarantined": sum(counts.values()), "by_reason": counts}
    dq["patients"]["valid_rows"] = spark.read.parquet(str(out_dir / "patients")).count()
    enc_v = spark.read.parquet(str(out_dir / "encounters"))
    dq["encounters"]["valid_rows"] = enc_v.count()
    dq["encounters"]["missing_reason_pct"] = round(
        enc_v.filter("encounter_class = 'inpatient'").select(
            F.avg((F.col("reason_desc") == "Unknown").cast("double"))).first()[0] or 0.0, 4)
    dq["conditions"]["valid_rows"] = spark.read.parquet(str(out_dir / "conditions")).count()
    pats.unpersist()
    return dq


# -------------------------------------------------------------------------- curate
def service_line(desc: F.Column, reason: F.Column) -> F.Column:
    """Map an inpatient encounter to an operational service line (transparent rules)."""
    d, r = F.lower(desc), F.lower(reason)
    return (F.when(d.contains("intensive care"), "Critical Care")
            .when(d.contains("transplant") | r.contains("transplant"), "Transplant")
            .when(d.contains("rehabilitation and detox") | r.rlike("drug abuse|alcohol|opioid"), "Behavioural Health")
            .when(d.contains("oncology") | r.rlike("carcinoma|neoplasm|malignant"), "Oncology")
            .when(r.rlike("myocardial|heart failure|coronary|aortic valve|cardiac|atrial|heart"), "Cardiology")
            .when(d.rlike("surg|orthopedic") | r.rlike("appendicitis|sterilization|fracture|ligament"), "Surgery")
            .otherwise("General Medicine"))


def payer_group(name: F.Column) -> F.Column:
    return (F.when(name.isin("Medicare", "Medicaid", "Dual Eligible"), "Public")
            .when(name == "NO_INSURANCE", "Uninsured")
            .when(name.isNull(), "Unknown").otherwise("Private"))


def los_band(los_days: F.Column) -> F.Column:
    expr = None
    for lo, hi, label in config.LOS_BANDS:
        cond = (los_days >= lo) & (los_days < hi)
        expr = F.when(cond, label) if expr is None else expr.when(cond, label)
    return expr


PLANNED_CYCLE_LINES = ["Oncology", "Transplant"]
SPELL_GAP_HOURS = 12


def stitch_spells(ip: DataFrame) -> DataFrame:
    """Merge contiguous/overlapping inpatient encounters of a patient into one hospital spell.

    Synthea (like real EHRs) records a ward -> ICU -> ward journey as separate encounters.
    Counting each as an admission would inflate admissions and turn transfers into
    0-day "readmissions". A new spell starts only when an encounter begins more than
    SPELL_GAP_HOURS after the latest discharge seen so far for that patient.
    The spell keeps the FIRST encounter's id, hospital, payer, description and reason.
    """
    w = Window.partitionBy("patient_id").orderBy("start_ts", "stop_ts")
    prev_max_stop = F.max("stop_ts").over(w.rowsBetween(Window.unboundedPreceding, -1))
    new_spell = (prev_max_stop.isNull() |
                 (F.unix_timestamp("start_ts") > F.unix_timestamp(prev_max_stop) + SPELL_GAP_HOURS * 3600)).cast("int")
    ip = ip.withColumn("new_spell", new_spell).withColumn("spell_no", F.sum("new_spell").over(w))
    first = lambda c: F.min_by(c, "start_ts").alias(c)
    return ip.groupBy("patient_id", "spell_no").agg(
        first("encounter_id"), first("organization_id"), first("payer_id"), first("encounter_desc"),
        first("reason_desc"), F.min("start_ts").alias("start_ts"), F.max("stop_ts").alias("stop_ts"),
        F.count("*").alias("n_segments"),
        F.max(F.lower("encounter_desc").contains("intensive care").cast("int")).alias("icu_in_spell")) \
        .drop("spell_no")


def build_stays(enc: DataFrame, pats: DataFrame, cond: DataFrame, orgs: DataFrame,
                payers: DataFrame, data_end: str) -> DataFrame:
    """One row per inpatient stay with point-in-time features and outcome labels.

    Leakage rules
      * history features use only encounters that STARTED before this admission;
      * condition flags use only conditions with onset strictly before the admission date and
        never conditions recorded during this stay;
      * the readmission label looks forward from discharge and is NULL (censored) when the
        30-day window passes the end of the data, or when the patient died in the stay.
    """
    spells = stitch_spells(enc.filter("encounter_class = 'inpatient'"))
    ed = enc.filter("encounter_class = 'emergency'").select(
        "patient_id", "start_ts", F.lit(0).alias("is_ip"), F.lit(1).alias("is_ed"), F.lit(None).cast("string").alias("encounter_id"))
    hosp = spells.select("patient_id", "start_ts", F.lit(1).alias("is_ip"), F.lit(0).alias("is_ed"), "encounter_id") \
        .unionByName(ed).withColumn("t", F.unix_timestamp("start_ts"))

    by_pat = Window.partitionBy("patient_id").orderBy("t")
    yr = by_pat.rangeBetween(-365 * 86400, -1)          # 365 days strictly before admission
    day = by_pat.rangeBetween(-86400, -1)               # 24 h before admission
    hist = (hosp
            .withColumn("prior_ip_365d", F.sum("is_ip").over(yr))
            .withColumn("prior_ed_365d", F.sum("is_ed").over(yr))
            .withColumn("via_ed", (F.coalesce(F.sum("is_ed").over(day), F.lit(0)) > 0).cast("int"))
            .filter("is_ip = 1").select("encounter_id", "prior_ip_365d", "prior_ed_365d", "via_ed"))
    ip = spells.join(hist, "encounter_id", "left")

    ip = ip.withColumn("service_line", service_line(F.col("encounter_desc"), F.col("reason_desc")))
    by_pat_ip = Window.partitionBy("patient_id").orderBy("start_ts")
    ip = (ip
          .withColumn("prev_stop", F.lag("stop_ts").over(by_pat_ip))
          .withColumn("next_start", F.lead("start_ts").over(by_pat_ip))
          .withColumn("next_reason", F.lead("reason_desc").over(by_pat_ip))
          .withColumn("prior_ip_ever", F.row_number().over(by_pat_ip) - 1))

    los = (F.unix_timestamp("stop_ts") - F.unix_timestamp("start_ts")) / 86400.0
    gap_next = (F.unix_timestamp("next_start") - F.unix_timestamp("stop_ts")) / 86400.0
    ip = (ip.withColumn("los_days", F.round(los, 3))
          .withColumn("los_band", los_band(F.col("los_days")))
          .withColumn("days_since_last_discharge",
                      F.round((F.unix_timestamp("start_ts") - F.unix_timestamp("prev_stop")) / 86400.0, 1))
          .withColumn("admit_date", F.to_date("start_ts"))
          .withColumn("discharge_date", F.to_date("stop_ts"))
          .withColumn("admit_dow", F.dayofweek("start_ts"))
          .withColumn("admit_month", F.month("start_ts"))
          .withColumn("admit_hour", F.hour("start_ts"))
          .withColumn("admit_year", F.year("start_ts")))

    # demographics (age at admission; race/ethnicity kept only for fairness audits)
    ip = ip.join(F.broadcast(pats.select("patient_id", "birth_date", "death_date", "gender", "race", "ethnicity")),
                 "patient_id", "left")
    ip = (ip.withColumn("age", F.floor(F.months_between("admit_date", "birth_date") / 12).cast("int"))
          .withColumn("age_group", F.when(F.col("age") < 18, "0-17").when(F.col("age") < 45, "18-44")
                      .when(F.col("age") < 65, "45-64").when(F.col("age") < 80, "65-79").otherwise("80+"))
          .withColumn("died_in_stay", (F.col("death_date").isNotNull() &
                                       (F.col("death_date") <= F.date_add("discharge_date", 1))).cast("int")))

    # point-in-time chronic conditions: non-equi join on onset date
    c = cond.select("patient_id", "cond_start", "cond_stop", "cond_desc", F.col("encounter_id").alias("cond_enc"))
    keys = ip.select("encounter_id", "patient_id", "admit_date")
    j = keys.join(c, "patient_id").where(
        (F.col("cond_start") < F.col("admit_date")) &
        (F.col("cond_stop").isNull() | (F.col("cond_stop") >= F.col("admit_date"))) &
        (F.col("cond_enc") != F.col("encounter_id")) &
        F.col("cond_desc").contains("(disorder)"))
    aggs = [F.countDistinct("cond_desc").alias("active_conditions")]
    aggs += [F.max(F.col("cond_desc").rlike(pat).cast("int")).alias(f"hx_{k}") for k, pat in CHRONIC_FLAGS.items()]
    feats = j.groupBy("encounter_id").agg(*aggs)
    ip = ip.join(feats, "encounter_id", "left")
    fill = {"active_conditions": 0, **{f"hx_{k}": 0 for k in CHRONIC_FLAGS},
            "prior_ip_365d": 0, "prior_ed_365d": 0}
    ip = ip.fillna(fill)

    # hospital + payer (small dimension tables -> broadcast join)
    ip = ip.join(F.broadcast(orgs), "organization_id", "left") \
           .join(F.broadcast(payers), "payer_id", "left") \
           .withColumn("payer_group", payer_group(F.col("payer_name")))

    # labels
    censored = F.col("stop_ts") > F.date_sub(F.lit(data_end).cast("date"), config.READMIT_WINDOW_DAYS)
    within = F.col("next_start").isNotNull() & (gap_next <= config.READMIT_WINDOW_DAYS)
    # Simplified version of the CMS planned-readmission idea: a return for the SAME reason in a
    # service line that runs scheduled treatment cycles (chemotherapy, transplant work-up) is planned.
    planned = within & (F.col("next_reason") == F.col("reason_desc")) & \
        F.col("service_line").isin(*PLANNED_CYCLE_LINES)
    unknown = censored | (F.col("died_in_stay") == 1)
    ip = (ip.withColumn("readmit_any_30d", F.when(unknown, F.lit(None).cast("int")).otherwise(within.cast("int")))
            .withColumn("planned_readmit", F.when(unknown, F.lit(None).cast("int")).otherwise(planned.cast("int")))
            .withColumn("readmit_30d", F.when(unknown, F.lit(None).cast("int"))
                        .otherwise((within & ~planned).cast("int"))))

    ip = ip.filter(F.col("admit_date") >= F.lit(config.INDEX_START).cast("date"))
    keep = ["encounter_id", "patient_id", "hospital", "hospital_city", "service_line", "encounter_desc",
            "reason_desc", "start_ts", "stop_ts", "admit_date", "discharge_date", "admit_year", "admit_month",
            "admit_dow", "admit_hour", "age", "age_group", "gender", "race", "ethnicity", "payer_group",
            "via_ed", "prior_ip_365d", "prior_ed_365d", "prior_ip_ever", "days_since_last_discharge",
            "active_conditions", *[f"hx_{k}" for k in CHRONIC_FLAGS],
            "n_segments", "icu_in_spell", "los_days", "los_band", "died_in_stay",
            "readmit_any_30d", "planned_readmit", "readmit_30d"]
    return ip.select(*keep)


def build_daily_census(stays: DataFrame) -> DataFrame:
    """Midnight census per day and service line (bed-occupancy proxy).

    Each stay is exploded into the midnights it spans (admit date .. discharge date - 1).
    """
    nights = stays.filter(F.col("discharge_date") > F.col("admit_date")).select(
        "service_line", F.explode(F.sequence("admit_date", F.date_sub("discharge_date", 1))).alias("date"))
    census = nights.groupBy("date", "service_line").agg(F.count("*").alias("census"))
    adm = stays.groupBy(F.col("admit_date").alias("date"), "service_line").agg(F.count("*").alias("admissions"))
    dis = stays.groupBy(F.col("discharge_date").alias("date"), "service_line").agg(F.count("*").alias("discharges"))
    out = census.join(adm, ["date", "service_line"], "full").join(dis, ["date", "service_line"], "full")
    # complete calendar x service line grid so zero-census nights are counted
    lines = out.select("service_line").distinct()
    cal = out.agg(F.min("date").alias("lo"), F.max("date").alias("hi")) \
             .select(F.explode(F.sequence("lo", "hi")).alias("date"))
    out = cal.crossJoin(lines).join(out, ["date", "service_line"], "left").fillna(0)
    beds = capacity_table(out)
    return (out.join(F.broadcast(beds), "service_line", "left")
               .withColumn("occupancy_est", F.round(F.col("census") / F.col("assumed_beds_SIMULATED"), 3))
               .withColumn("year", F.year("date")))


def capacity_table(census: DataFrame) -> DataFrame:
    """SIMULATED bed capacity per service line (see config.ASSUMED_BEDS)."""
    if config.ASSUMED_BEDS:
        rows = list(config.ASSUMED_BEDS.items())
        return census.sparkSession.createDataFrame(rows, ["service_line", "assumed_beds_SIMULATED"])
    return census.groupBy("service_line").agg(
        F.greatest(F.lit(config.MIN_BEDS),
                   F.ceil(F.percentile_approx("census", 0.95) / F.lit(config.CAPACITY_P95_TARGET)))
        .cast("int").alias("assumed_beds_SIMULATED"))


def build_daily_hospital(enc: DataFrame, census: DataFrame) -> DataFrame:
    ed = (enc.filter("encounter_class = 'emergency'")
          .groupBy(F.to_date("start_ts").alias("date")).agg(F.count("*").alias("ed_visits")))
    tot = census.groupBy("date").agg(F.sum("census").alias("census"), F.sum("admissions").alias("admissions"),
                                     F.sum("discharges").alias("discharges"),
                                     F.sum("assumed_beds_SIMULATED").alias("assumed_beds_SIMULATED"))
    # census already has a full calendar grid; ED visits are joined on top
    out = tot.join(ed, "date", "left").fillna(0)
    return (out.withColumn("occupancy_est", F.round(F.col("census") / F.col("assumed_beds_SIMULATED"), 3))
               .withColumn("dow", F.dayofweek("date")).withColumn("year", F.year("date")))


KPI_SQL = """
SELECT date_trunc('month', s.admit_date)                   AS month,
       s.service_line,
       COUNT(*)                                             AS admissions,
       ROUND(AVG(s.los_days), 2)                            AS alos_days,
       ROUND(percentile_approx(s.los_days, 0.5), 2)         AS median_los_days,
       ROUND(percentile_approx(s.los_days, 0.9), 2)         AS p90_los_days,
       ROUND(AVG(CASE WHEN s.los_band = 'Long (7d+)' THEN 1.0 ELSE 0.0 END), 4) AS long_stay_rate,
       ROUND(AVG(s.readmit_30d), 4)                         AS readmit_30d_rate,
       ROUND(AVG(s.readmit_any_30d), 4)                     AS readmit_any_30d_rate,
       ROUND(AVG(s.icu_in_spell), 4)                        AS icu_rate,
       SUM(CASE WHEN s.readmit_30d IS NOT NULL THEN 1 ELSE 0 END) AS readmit_eligible,
       ROUND(AVG(s.via_ed), 4)                              AS via_ed_rate,
       ROUND(AVG(s.age), 1)                                 AS mean_age
FROM stays s
GROUP BY 1, 2
"""

OCC_SQL = """
SELECT date_trunc('month', date) AS month, service_line,
       ROUND(AVG(occupancy_est), 3) AS avg_occupancy_est,
       ROUND(MAX(occupancy_est), 3) AS peak_occupancy_est,
       SUM(CASE WHEN occupancy_est >= {alert} THEN 1 ELSE 0 END) AS pressure_days,
       SUM(discharges) AS discharges
FROM census GROUP BY 1, 2
"""


def run_curate(spark: SparkSession, manifest: dict, in_dir: Path = None, out_dir: Path = None) -> dict:
    in_dir, out_dir = in_dir or config.VALIDATED, out_dir or config.CURATED
    enc = spark.read.parquet(str(in_dir / "encounters"))
    pats = spark.read.parquet(str(in_dir / "patients"))
    cond = spark.read.parquet(str(in_dir / "conditions"))
    orgs = spark.read.parquet(str(in_dir / "organizations"))
    payers = spark.read.parquet(str(in_dir / "payers"))

    # partition pruning: only hospital encounter classes are read from disk
    enc = enc.filter(F.col("encounter_class").isin(*HOSPITAL_CLASSES)).cache()
    data_end = str(enc.agg(F.max(F.to_date("stop_ts"))).first()[0])
    manifest["data_end"] = data_end

    stays = build_stays(enc, pats, cond, orgs, payers, data_end).cache()
    # save the physical plan (DAG evidence for the report / viva)
    plan = stays._jdf.queryExecution().executedPlan().toString()
    (config.LOGS / "stays_physical_plan.txt").write_text(plan)

    stays.repartition("admit_year").write.mode("overwrite").partitionBy("admit_year") \
         .parquet(str(out_dir / "inpatient_stays"))
    stays = spark.read.parquet(str(out_dir / "inpatient_stays")).cache()

    census = build_daily_census(stays).cache()
    census.write.mode("overwrite").partitionBy("year").parquet(str(out_dir / "daily_census"))
    build_daily_hospital(enc, census).write.mode("overwrite").parquet(str(out_dir / "daily_hospital"))

    stays.createOrReplaceTempView("stays")
    census.createOrReplaceTempView("census")
    kpi = spark.sql(KPI_SQL).join(spark.sql(OCC_SQL.format(alert=config.OCCUPANCY_ALERT)),
                                  ["month", "service_line"], "left")
    kpi.write.mode("overwrite").parquet(str(out_dir / "kpi_monthly"))
    spark.sql("""SELECT hospital, hospital_city, COUNT(*) AS admissions, ROUND(AVG(los_days),2) AS alos_days,
                        ROUND(AVG(readmit_30d),4) AS readmit_30d_rate, MIN(admit_date) AS first_admit,
                        MAX(admit_date) AS last_admit
                 FROM stays GROUP BY hospital, hospital_city""") \
        .write.mode("overwrite").parquet(str(out_dir / "hospital_summary"))

    out = {"stays": stays.count(), "census_rows": census.count(),
           "readmit_labelled": stays.filter("readmit_30d IS NOT NULL").count(),
           "raw_inpatient_encounters": enc.filter("encounter_class = 'inpatient'").count(),
           "multi_segment_spells": stays.filter("n_segments > 1").count(),
           "readmit_any_rate": round(stays.agg(F.avg("readmit_any_30d")).first()[0] or 0, 4),
           "planned_readmit_rate": round(stays.agg(F.avg("planned_readmit")).first()[0] or 0, 4),
           "readmit_rate": round(stays.agg(F.avg("readmit_30d")).first()[0] or 0, 4),
           "first_admit": str(stays.agg(F.min("admit_date")).first()[0]),
           "last_admit": str(stays.agg(F.max("admit_date")).first()[0])}
    enc.unpersist(); stays.unpersist(); census.unpersist()
    return out


# ---------------------------------------------------------------------------- main
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Hospital ops pipeline")
    ap.add_argument("--stage", choices=["all", "ingest", "validate", "curate"], default="all")
    args = ap.parse_args(argv)
    config.ensure_dirs()
    run_id = datetime.now().strftime("%Y%m%d_%H%M%S")
    latest = config.LOGS / "run_manifest_latest.json"
    manifest = {}
    if args.stage != "all" and latest.exists():   # partial re-run keeps earlier stage results
        import json
        manifest = json.loads(latest.read_text())
    manifest.update({"run_id": run_id, "started": datetime.now().isoformat(), "stage_arg": args.stage,
                     "salt_from_env": "HOSPOPS_SALT" in __import__("os").environ})
    spark = get_spark("hospops-pipeline")
    ok = True
    try:
        if args.stage in ("all", "ingest"):
            with stage(log, "ingest", manifest):
                manifest["raw"] = ingest_manifest()
        if args.stage in ("all", "validate"):
            with stage(log, "validate", manifest):
                manifest["data_quality"] = run_validate(spark, manifest)
                log.info("DQ summary: %s", {k: v.get("quarantined") for k, v in manifest["data_quality"].items()})
        if args.stage in ("all", "curate"):
            with stage(log, "curate", manifest):
                manifest["curated"] = run_curate(spark, manifest)
                log.info("Curated: %s", manifest["curated"])
    except Exception:
        ok = False
    finally:
        manifest["finished"] = datetime.now().isoformat()
        manifest["status"] = "ok" if ok else "failed"
        write_json(config.LOGS / f"run_manifest_{run_id}.json", manifest)
        write_json(config.LOGS / "run_manifest_latest.json", manifest)
        spark.stop()
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
