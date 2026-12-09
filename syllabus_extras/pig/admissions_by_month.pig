-- Unit 4 (Pig Latin): monthly inpatient admissions and mean LOS per service-line proxy from RAW encounters.
-- Run on the cluster:  pig -x mapreduce -param INPUT=/user/$USER/hospops/raw/encounters.csv admissions_by_month.pig
-- or locally:          pig -x local -param INPUT=../../data/raw/encounters.csv admissions_by_month.pig
raw   = LOAD '$INPUT' USING PigStorage(',') AS (id:chararray, start:chararray, stop:chararray, patient:chararray,
          org:chararray, provider:chararray, payer:chararray, cls:chararray, code:chararray, descr:chararray,
          base_cost:double, claim_cost:double, coverage:double, reason_code:chararray, reason:chararray);
ip    = FILTER raw BY cls == 'inpatient' AND start IS NOT NULL AND stop IS NOT NULL;
typed = FOREACH ip GENERATE id, patient,
          SUBSTRING(start, 0, 7) AS month,
          (ToUnixTime(ToDate(stop, 'yyyy-MM-dd\'T\'HH:mm:ss\'Z\'')) - ToUnixTime(ToDate(start, 'yyyy-MM-dd\'T\'HH:mm:ss\'Z\''))) / 86400.0 AS los,
          (descr MATCHES '.*intensive care.*' ? 'Critical Care' : (reason MATCHES '.*(carcinoma|neoplasm|malignant).*' ? 'Oncology' : 'Other')) AS line;
valid = FILTER typed BY los >= 0;
dedup = DISTINCT valid;
grp   = GROUP dedup BY (month, line);
out   = FOREACH grp GENERATE FLATTEN(group) AS (month, line), COUNT(dedup) AS admissions, AVG(dedup.los) AS mean_los;
srt   = ORDER out BY month, line;
STORE srt INTO 'pig_out/admissions_by_month' USING PigStorage('\t');
-- Note: the quoted CSV reason field can contain commas; Pig's PigStorage does not parse quotes,
-- so a few rows mis-split. CSVExcelStorage (piggybank) fixes this -- a good viva discussion point
-- on why the main pipeline uses Spark's CSV reader instead.
