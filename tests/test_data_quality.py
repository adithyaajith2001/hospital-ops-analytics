"""Data-quality tests: validation rules on bad input, and invariants on the real curated outputs."""
import json
from pathlib import Path

import pandas as pd
import pytest
from pyspark.sql import Row

from hospops import config
from hospops.schemas import string_schema
from hospops.pipeline import SchemaError, read_raw, validate_encounters, validate_patients

GOOD = dict(Id="E1", START="2020-01-01T10:00:00Z", STOP="2020-01-03T10:00:00Z", PATIENT="P1", ORGANIZATION="o",
            PAYER="p", ENCOUNTERCLASS="inpatient", CODE="1", DESCRIPTION="Hospital admission",
            REASONCODE="", REASONDESCRIPTION=None)


def raw_enc(**kw):
    return Row(**{**GOOD, **kw})


def test_encounter_rules_quarantine_each_fault(spark):
    rows = [raw_enc(), raw_enc(),                                            # duplicate id
            raw_enc(Id="E2", STOP="2019-12-31T00:00:00Z"),                  # stop before start
            raw_enc(Id="E3", START="31/02/2020"),                           # bad timestamp
            raw_enc(Id="E4", ENCOUNTERCLASS="INPT??"),                      # unknown class
            raw_enc(Id="E5", PATIENT="ghost"),                              # orphan patient
            raw_enc(Id="E6", STOP="2021-06-01T00:00:00Z"),                  # LOS > 365 days
            raw_enc(Id="E7", STOP=None)]                                    # missing stop
    pats = spark.createDataFrame([Row(patient_raw="P1")])
    good, bad = validate_encounters(spark.createDataFrame(rows, string_schema(list(GOOD))), pats)
    reasons = sorted(r.dq_reason for r in bad.collect())
    assert reasons == sorted(["duplicate_id", "stop_before_start", "bad_start_ts", "unknown_encounter_class",
                              "orphan_patient", "implausible_los", "missing_stop_ts"])
    g = good.collect()
    assert len(g) == 1
    assert g[0].reason_desc == "Unknown", "missing reason is kept and labelled, not dropped"
    assert len(g[0].patient_id) == 16 and g[0].patient_id != "P1", "ids are pseudonymised"


def test_patient_validation_drops_pii_and_bad_rows(spark):
    df = spark.createDataFrame([
        Row(Id="P1", BIRTHDATE="1950-01-01", DEATHDATE=None, RACE="White", ETHNICITY="x", GENDER="f",
            SSN="999-11-2222", FIRST="Ann", LAST="Lee", ADDRESS="1 St", LAT="1.0", LON="2.0"),
        Row(Id="P2", BIRTHDATE="not-a-date", DEATHDATE=None, RACE="x", ETHNICITY="x", GENDER="M",
            SSN="1", FIRST="a", LAST="b", ADDRESS="c", LAT="1", LON="2"),
        Row(Id="P3", BIRTHDATE="1990-01-01", DEATHDATE=None, RACE="x", ETHNICITY="x", GENDER="Z",
            SSN="1", FIRST="a", LAST="b", ADDRESS="c", LAT="1", LON="2")],
        string_schema(["Id", "BIRTHDATE", "DEATHDATE", "RACE", "ETHNICITY", "GENDER", "SSN", "FIRST", "LAST",
                       "ADDRESS", "LAT", "LON"]))
    good, bad = validate_patients(df)
    assert {"SSN", "FIRST", "LAST", "ADDRESS", "LAT", "LON"}.isdisjoint(good.columns)
    assert good.count() == 1 and good.first().gender == "F" and good.first().race == "white"
    assert sorted(r.dq_reason for r in bad.collect()) == ["bad_birthdate", "bad_gender"]


def test_missing_required_column_fails_fast(spark, tmp_path):
    (tmp_path / "payers.csv").write_text("Id,WRONG\n1,x\n")
    with pytest.raises(SchemaError):
        read_raw(spark, "payers", tmp_path)


# ---------------------------------------------------------------- real-output invariants
needs_outputs = pytest.mark.skipif(not (config.CURATED / "inpatient_stays").exists(),
                                   reason="run `python run_all.py` first")


@needs_outputs
def test_injected_faults_all_caught():
    man = json.loads((config.LOGS / "run_manifest_latest.json").read_text())
    exp_path = config.RAW / "INJECTED_FAULTS_expected.json"
    if not exp_path.exists():
        pytest.skip("no injected faults in this run")
    exp = json.loads(exp_path.read_text())
    got = man["data_quality"]["encounters"]["by_reason"]
    for reason, n in exp.items():
        if reason.startswith("kept_"):
            continue
        assert got.get(reason) == n, f"{reason}: expected {n}, quarantined {got.get(reason)}"


@needs_outputs
def test_curated_stays_invariants():
    s = pd.read_parquet(config.CURATED / "inpatient_stays")
    assert s["encounter_id"].is_unique
    assert (s["los_days"] >= 0).all()
    assert (s["stop_ts"] >= s["start_ts"]).all()
    assert pd.to_datetime(s["admit_date"]).min() >= pd.Timestamp(config.INDEX_START), "stale partitions left behind?"
    assert s["patient_id"].str.len().eq(16).all()
    assert not {"SSN", "FIRST", "LAST", "ADDRESS", "LAT", "LON", "birth_date"} & set(s.columns)
    assert s["service_line"].notna().all() and s["los_band"].notna().all()
    assert s["readmit_30d"].dropna().isin([0, 1]).all()
    # unplanned + planned = any
    lab = s.dropna(subset=["readmit_any_30d"])
    assert ((lab["readmit_30d"] + lab["planned_readmit"]) == lab["readmit_any_30d"]).all()


@needs_outputs
def test_census_matches_stays():
    s = pd.read_parquet(config.CURATED / "inpatient_stays")
    c = pd.read_parquet(config.CURATED / "daily_census")
    nights = (pd.to_datetime(s["discharge_date"]) - pd.to_datetime(s["admit_date"])).dt.days.clip(lower=0).sum()
    assert c["census"].sum() == nights, "bed-days in census must equal total nights of all stays"
    assert c["admissions"].sum() == len(s)


@needs_outputs
def test_raw_is_preserved():
    from hospops.pipeline import sha256
    man = json.loads((config.LOGS / "run_manifest_latest.json").read_text())
    for name, meta in list(man["raw"].items())[:3]:
        assert sha256(config.RAW / name) == meta["sha256"], f"{name} changed after ingestion"
