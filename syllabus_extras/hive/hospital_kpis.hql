-- Unit 4 (Hive): external tables over the curated Parquet layer + KPI queries.
-- Runs on Hive, or locally through Spark SQL: python syllabus_extras/hive/run_hive_sql.py
CREATE DATABASE IF NOT EXISTS hospops;
USE hospops;

DROP TABLE IF EXISTS stays;
CREATE EXTERNAL TABLE stays
STORED AS PARQUET
LOCATION '${CURATED}/inpatient_stays';      -- partitioned by admit_year on disk
MSCK REPAIR TABLE stays;                    -- register the admit_year=... folders as partitions

DROP TABLE IF EXISTS census;
CREATE EXTERNAL TABLE census
STORED AS PARQUET
LOCATION '${CURATED}/daily_census';
MSCK REPAIR TABLE census;

-- KPI 1: yearly admissions, ALOS and long-stay rate by service line
SELECT admit_year, service_line, COUNT(*) AS admissions,
       ROUND(AVG(los_days), 2) AS alos,
       ROUND(AVG(CASE WHEN los_days >= 7 THEN 1 ELSE 0 END), 3) AS long_stay_rate
FROM stays GROUP BY admit_year, service_line ORDER BY admit_year, admissions DESC;

-- KPI 2: busiest weekdays for admissions (demand pressure)
SELECT admit_dow, COUNT(*) AS admissions FROM stays GROUP BY admit_dow ORDER BY admissions DESC;

-- KPI 3: pressure days per service line (occupancy estimate >= 0.85, SIMULATED capacity)
SELECT service_line, SUM(CASE WHEN occupancy_est >= 0.85 THEN 1 ELSE 0 END) AS pressure_days,
       ROUND(AVG(occupancy_est), 3) AS avg_occupancy_est
FROM census GROUP BY service_line ORDER BY pressure_days DESC;

-- KPI 4: 30-day return vs unplanned readmission by payer group
SELECT payer_group, COUNT(*) AS spells, ROUND(AVG(readmit_any_30d), 3) AS return_30d,
       ROUND(AVG(readmit_30d), 3) AS unplanned_30d
FROM stays WHERE readmit_any_30d IS NOT NULL GROUP BY payer_group;
