"""Write a small file of DELIBERATELY BROKEN encounter rows into data/raw/.

Synthea output is clean, so on its own it would never exercise the pipeline's
quarantine logic. This script copies 60 real encounter rows and breaks them in
known ways. The file name says INJECTED_FAULTS and every row is SIMULATED; the
expected quarantine counts are written next to it so the DQ report can be
checked against them (tests/test_data_quality.py does exactly that).
"""
import csv
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
OUT = RAW / "encounters_zz_INJECTED_FAULTS.csv"


def main(seed: int = 8) -> None:
    random.seed(seed)
    src = RAW / "encounters.csv"
    with open(src, newline="") as f:
        reader = csv.DictReader(f)
        fields = reader.fieldnames
        rows = [r for _, r in zip(range(5000), reader) if r["ENCOUNTERCLASS"] in ("inpatient", "emergency")]
    sample = random.sample(rows, 60)
    out, expected = [], {}

    def add(kind, r):
        out.append(r)
        expected[kind] = expected.get(kind, 0) + 1

    for i, r in enumerate(sample):
        r = dict(r)
        k = i % 6
        if k == 0:                      # exact duplicate of an existing transaction
            add("duplicate_id", r)
        elif k == 1:                    # stop before start
            r["STOP"], r["START"] = r["START"], r["STOP"]
            r["Id"] = r["Id"][:-4] + "f001"
            add("stop_before_start", r)
        elif k == 2:                    # unparseable timestamp
            r["START"] = "31/02/2020 25:61"
            r["Id"] = r["Id"][:-4] + "f002"
            add("bad_start_ts", r)
        elif k == 3:                    # unknown encounter class
            r["ENCOUNTERCLASS"] = "INPT??"
            r["Id"] = r["Id"][:-4] + "f003"
            add("unknown_encounter_class", r)
        elif k == 4:                    # orphan patient id
            r["PATIENT"] = "00000000-0000-0000-0000-%012d" % i
            r["Id"] = r["Id"][:-4] + "f004"
            add("orphan_patient", r)
        else:                           # missing reason -> kept, labelled 'Unknown' (not quarantined)
            r["REASONCODE"], r["REASONDESCRIPTION"] = "", ""
            r["Id"] = r["Id"][:-4] + "f005"
            expected["kept_missing_reason"] = expected.get("kept_missing_reason", 0) + 1
            out.append(r)
    with open(OUT, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(out)
    (RAW / "INJECTED_FAULTS_expected.json").write_text(json.dumps(expected, indent=2))
    print(f"wrote {len(out)} simulated faulty rows to {OUT.name}: {expected}")


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 8)
