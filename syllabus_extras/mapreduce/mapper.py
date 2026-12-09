#!/usr/bin/env python3
"""Unit 3 (MapReduce): Hadoop Streaming mapper. Input: raw encounters.csv lines.
Emits  <service_line>\t<los_days>  for each inpatient encounter (same rules as the Spark pipeline,
simplified: transfers are NOT stitched here, which is why MR counts differ from Spark spells)."""
import csv
import sys
from datetime import datetime

def line(desc, reason):
    d, r = desc.lower(), reason.lower()
    if "intensive care" in d: return "Critical Care"
    if "transplant" in d or "transplant" in r: return "Transplant"
    if "rehabilitation and detox" in d or any(k in r for k in ("drug abuse", "alcohol", "opioid")): return "Behavioural Health"
    if "oncology" in d or any(k in r for k in ("carcinoma", "neoplasm", "malignant")): return "Oncology"
    if any(k in r for k in ("myocardial", "heart failure", "coronary", "aortic valve", "cardiac", "atrial", "heart")): return "Cardiology"
    if "surg" in d or "orthopedic" in d or any(k in r for k in ("appendicitis", "sterilization", "fracture", "ligament")): return "Surgery"
    return "General Medicine"

for row in csv.reader(sys.stdin):
    if len(row) < 15 or row[0] == "Id" or row[7] != "inpatient":
        continue
    try:
        a = datetime.strptime(row[1], "%Y-%m-%dT%H:%M:%SZ"); b = datetime.strptime(row[2], "%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        sys.stderr.write("reporter:counter:dq,bad_timestamp,1\n"); continue
    if b < a:
        sys.stderr.write("reporter:counter:dq,stop_before_start,1\n"); continue
    print(f"{line(row[9], row[14])}\t{(b - a).total_seconds() / 86400:.4f}")
