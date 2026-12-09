"""Unit tests for the Spark transformations (small hand-made inputs, known answers)."""
from datetime import date, datetime

import pyspark.sql.functions as F
from pyspark.sql import Row

from hospops.pipeline import (build_daily_census, build_stays, los_band, payer_group, service_line,
                              stitch_spells)


def ts(s):
    return datetime.fromisoformat(s)


def enc_row(eid, pid, start, stop, cls="inpatient", desc="Hospital admission (procedure)",
            reason="Pneumonia (disorder)", org="o1", payer="p1"):
    return Row(encounter_id=eid, patient_id=pid, start_ts=ts(start), stop_ts=ts(stop), encounter_class=cls,
               encounter_desc=desc, reason_desc=reason, organization_id=org, payer_id=payer)


def test_service_line_rules(spark):
    cases = [("Admission to intensive care unit (procedure)", "x", "Critical Care"),
             ("Admission to surgical transplant department (procedure)", "x", "Transplant"),
             ("Drug rehabilitation and detoxification (regime/therapy)", "Dependent drug abuse (disorder)", "Behavioural Health"),
             ("Encounter for problem (procedure)", "Non-small cell carcinoma of lung (disorder)", "Oncology"),
             ("Hospital admission (procedure)", "Chronic congestive heart failure (disorder)", "Cardiology"),
             ("Admission to surgical department (procedure)", "Sterilization requested (situation)", "Surgery"),
             ("Hospital admission (procedure)", "Pneumonia (disorder)", "General Medicine")]
    df = spark.createDataFrame([(d, r) for d, r, _ in cases], ["d", "r"])
    got = [x[0] for x in df.select(service_line(F.col("d"), F.col("r"))).collect()]
    assert got == [c[2] for c in cases]


def test_payer_group_and_los_band(spark):
    df = spark.createDataFrame([("Medicare", 1.0), ("NO_INSURANCE", 3.0), ("Aetna", 6.99), (None, 7.0)], ["p", "los"])
    out = df.select(payer_group(F.col("p")).alias("g"), los_band(F.col("los")).alias("b")).collect()
    assert [r.g for r in out] == ["Public", "Uninsured", "Private", "Unknown"]
    assert [r.b for r in out] == ["Short (<3d)", "Medium (3-6d)", "Medium (3-6d)", "Long (7d+)"]


def test_stitch_spells_merges_transfers_but_not_new_admissions(spark):
    rows = [
        enc_row("a1", "P", "2020-01-01T10:00:00", "2020-01-03T09:00:00"),
        enc_row("a2", "P", "2020-01-03T09:00:00", "2020-01-05T09:00:00",
                desc="Patient transfer to intensive care unit (procedure)"),      # transfer: same spell
        enc_row("a3", "P", "2020-01-04T09:00:00", "2020-01-04T20:00:00"),          # overlapping: same spell
        enc_row("b1", "P", "2020-01-20T09:00:00", "2020-01-22T09:00:00"),          # 15 days later: new spell
    ]
    spells = stitch_spells(spark.createDataFrame(rows)).orderBy("start_ts").collect()
    assert len(spells) == 2
    first = spells[0]
    assert first.encounter_id == "a1" and first.n_segments == 3 and first.icu_in_spell == 1
    assert first.stop_ts == ts("2020-01-05T09:00:00")
    assert spells[1].n_segments == 1


def _fixture(spark):
    enc = spark.createDataFrame([
        enc_row("e0", "P1", "2019-06-01T08:00:00", "2019-06-01T12:00:00", cls="emergency", desc="ED visit"),
        enc_row("i1", "P1", "2019-06-01T13:00:00", "2019-06-04T10:00:00"),   # via ED
        enc_row("i2", "P1", "2019-06-20T10:00:00", "2019-06-30T10:00:00"),   # readmission 16 d later
        enc_row("i3", "P2", "2019-07-01T10:00:00", "2019-07-02T10:00:00",
                reason="Non-small cell carcinoma of lung (disorder)"),
        enc_row("i4", "P2", "2019-07-20T10:00:00", "2019-07-21T10:00:00",
                reason="Non-small cell carcinoma of lung (disorder)"),        # planned cycle
        enc_row("i5", "P3", "2019-12-10T10:00:00", "2019-12-12T10:00:00"),   # censored (near data end)
    ])
    pats = spark.createDataFrame([
        Row(patient_id="P1", birth_date=date(1950, 1, 1), death_date=None, gender="F", race="white", ethnicity="x"),
        Row(patient_id="P2", birth_date=date(1980, 1, 1), death_date=None, gender="M", race="black", ethnicity="x"),
        Row(patient_id="P3", birth_date=date(2000, 1, 1), death_date=None, gender="M", race="asian", ethnicity="x")],
        "patient_id string, birth_date date, death_date date, gender string, race string, ethnicity string")
    cond = spark.createDataFrame([
        Row(patient_id="P1", cond_start=date(2010, 1, 1), cond_stop=None, cond_desc="chronic congestive heart failure (disorder)", encounter_id="old"),
        Row(patient_id="P1", cond_start=date(2019, 6, 2), cond_stop=None, cond_desc="diabetes mellitus (disorder)", encounter_id="i1"),
    ], "patient_id string, cond_start date, cond_stop date, cond_desc string, encounter_id string")
    orgs = spark.createDataFrame([Row(organization_id="o1", hospital="H1", hospital_city="C")])
    payers = spark.createDataFrame([Row(payer_id="p1", payer_name="Medicare")])
    return enc, pats, cond, orgs, payers


def test_build_stays_features_and_labels(spark, monkeypatch):
    from hospops import config
    monkeypatch.setattr(config, "INDEX_START", "2019-01-01")
    s = {r.encounter_id: r for r in build_stays(*_fixture(spark), data_end="2019-12-31").collect()}
    assert set(s) == {"i1", "i2", "i3", "i4", "i5"}
    # point-in-time history
    assert s["i1"].via_ed == 1 and s["i1"].prior_ip_365d == 0 and s["i1"].prior_ed_365d == 1
    assert s["i2"].prior_ip_365d == 1 and s["i2"].days_since_last_discharge == 16.0
    # condition with onset AFTER admission (diabetes on 2019-06-02) must not leak into i1
    assert s["i1"].hx_chf == 1 and s["i1"].hx_diabetes == 0
    # labels
    assert s["i1"].readmit_any_30d == 1 and s["i1"].readmit_30d == 1 and s["i1"].planned_readmit == 0
    assert s["i3"].service_line == "Oncology" and s["i3"].planned_readmit == 1 and s["i3"].readmit_30d == 0
    assert s["i5"].readmit_30d is None, "label window passes data end -> censored"
    assert s["i1"].age == 69 and s["i1"].los_days == 2.875 and s["i1"].los_band == "Short (<3d)"


def test_daily_census_counts_midnights(spark):
    stays = spark.createDataFrame([
        Row(service_line="A", admit_date=date(2020, 1, 1), discharge_date=date(2020, 1, 4)),   # nights 1,2,3
        Row(service_line="A", admit_date=date(2020, 1, 2), discharge_date=date(2020, 1, 3)),   # night 2
        Row(service_line="A", admit_date=date(2020, 1, 3), discharge_date=date(2020, 1, 3)),   # same day: 0 nights
    ])
    c = {r.date: r for r in build_daily_census(stays).collect()}
    assert [c[date(2020, 1, d)].census for d in (1, 2, 3, 4)] == [1, 2, 1, 0]
    assert c[date(2020, 1, 3)].admissions == 1 and c[date(2020, 1, 3)].discharges == 2
    assert c[date(2020, 1, 1)].assumed_beds_SIMULATED >= 2
