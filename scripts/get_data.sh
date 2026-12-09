#!/usr/bin/env bash
# Generate the synthetic dataset used by the project (reproducible: fixed seeds).
# Requires Java 11+. Takes ~15-20 minutes on a 2-core laptop. Output: data/raw/*.csv (~340 MB)
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p tools data/raw
JAR=tools/synthea-with-dependencies.jar
if [ ! -f "$JAR" ]; then
  curl -L -o "$JAR" https://github.com/synthetichealth/synthea/releases/download/master-branch-latest/synthea-with-dependencies.jar
fi
rm -rf tools/synthea_out
java -Xmx5g -jar "$JAR" -s 2548 -cs 8 -p 12000 \
  --exporter.csv.export=true \
  --exporter.csv.included_files=patients.csv,encounters.csv,conditions.csv,organizations.csv,payers.csv \
  --exporter.fhir.export=false --exporter.hospital.fhir.export=false --exporter.practitioner.fhir.export=false \
  --exporter.years_of_history=10 --exporter.baseDirectory=tools/synthea_out Massachusetts
cp tools/synthea_out/csv/*.csv data/raw/
echo "Data ready in data/raw/. Next: python run_all.py"
# Note: Synthea's "-p 12000" counts living patients; it also generates the deceased (13,708 total in our run).
# Synthea simulates up to today's date, so a later run produces slightly different recent records.
