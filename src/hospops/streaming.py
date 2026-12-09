"""SIMULATED streaming: replay admission events from files through Spark Structured Streaming.

This is NOT a production stream (no Kafka, no HL7 feed). A replay thread writes
timestamped admission events from the curated stays table into data/stream_in/
as small CSV files at a controlled rate. A Structured Streaming query reads the
folder (file source, 1 file per trigger), keeps a 1-day tumbling window count
of admissions per service line with a watermark, and writes each micro-batch
result with foreachBatch. Per-batch latency is logged as "local simulation latency".

Run: python -m hospops.streaming --events 200 --batch-size 20 --interval 1.0
"""
from __future__ import annotations

import argparse
import shutil
import threading
import time
from datetime import datetime

import pandas as pd
from pyspark.sql import functions as F
from pyspark.sql.types import StringType, StructField, StructType, TimestampType, DoubleType

from . import config
from .spark_utils import get_logger, get_spark, write_json

log = get_logger("hospops.stream")
SCHEMA = StructType([StructField("event_ts", TimestampType()), StructField("encounter_id", StringType()),
                     StructField("service_line", StringType()), StructField("hospital", StringType()),
                     StructField("written_at", DoubleType())])


def replay(events: pd.DataFrame, batch_size: int, interval: float, stop: threading.Event) -> None:
    config.STREAM_IN.mkdir(parents=True, exist_ok=True)
    for i in range(0, len(events), batch_size):
        if stop.is_set():
            return
        chunk = events.iloc[i:i + batch_size].copy()
        chunk["written_at"] = time.time()
        tmp = config.STREAM_IN / f".tmp_{i:06d}.csv"
        chunk.to_csv(tmp, index=False, header=False, date_format="%Y-%m-%d %H:%M:%S")
        tmp.rename(config.STREAM_IN / f"events_{i:06d}.csv")   # atomic: Spark never sees half a file
        time.sleep(interval)


def run(n_events: int = 200, batch_size: int = 20, interval: float = 1.0) -> dict:
    stays = pd.read_parquet(config.CURATED / "inpatient_stays",
                            columns=["start_ts", "encounter_id", "service_line", "hospital"])
    events = stays.sort_values("start_ts").tail(n_events).rename(columns={"start_ts": "event_ts"})
    for p in (config.STREAM_IN, config.STREAM_OUT, config.DATA / "stream_checkpoint"):
        shutil.rmtree(p, ignore_errors=True)
    config.STREAM_IN.mkdir(parents=True)

    spark = get_spark("hospops-stream", partitions=4)
    stream = (spark.readStream.schema(SCHEMA).option("maxFilesPerTrigger", 1).csv(str(config.STREAM_IN)))
    agg = (stream.withWatermark("event_ts", "2 days")
           .groupBy(F.window("event_ts", "1 day").alias("w"), "service_line")
           .agg(F.count("*").alias("admissions"), F.max("written_at").alias("last_written_at")))
    batches = []

    def sink(df, batch_id):
        t = time.time()
        out = df.select(F.col("w.start").alias("window_start"), "service_line", "admissions", "last_written_at")
        pdf = out.toPandas()
        if len(pdf):
            out.withColumn("batch_id", F.lit(batch_id)).withColumn("label", F.lit("SIMULATED STREAM REPLAY")) \
               .write.mode("append").parquet(str(config.STREAM_OUT))
            batches.append({"batch_id": batch_id, "rows_updated": int(len(pdf)),
                            "latency_s": round(t - float(pdf["last_written_at"].max()), 3)})

    q = (agg.writeStream.outputMode("update").foreachBatch(sink)
         .option("checkpointLocation", str(config.DATA / "stream_checkpoint"))
         .trigger(processingTime="1 second").start())
    stop = threading.Event()
    writer = threading.Thread(target=replay, args=(events, batch_size, interval, stop), daemon=True)
    t0 = time.time()
    writer.start()
    writer.join()
    n_files = len(list(config.STREAM_IN.glob("events_*.csv")))
    # wait until every file has been consumed (or time out)
    deadline = time.time() + 120
    while time.time() < deadline:
        prog = q.recentProgress
        done = sum(p.get("numInputRows", 0) for p in prog)
        if done >= len(events):
            break
        time.sleep(1)
    q.stop()
    lat = [b["latency_s"] for b in batches]
    summary = {"label": "SIMULATED streaming replay (file source), not production streaming",
               "events": int(len(events)), "files": n_files, "batches": len(batches),
               "event_time_from": str(events.event_ts.min()), "event_time_to": str(events.event_ts.max()),
               "wall_seconds": round(time.time() - t0, 1),
               "latency_median_s": round(float(pd.Series(lat).median()), 3) if lat else None,
               "latency_p95_s": round(float(pd.Series(lat).quantile(0.95)), 3) if lat else None,
               "run_at": datetime.now().isoformat(), "batch_log": batches}
    write_json(config.REPORTS / "stream_metrics.json", summary)
    log.info("stream replay: %s", {k: v for k, v in summary.items() if k != "batch_log"})
    spark.stop()
    return summary


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--events", type=int, default=200)
    ap.add_argument("--batch-size", type=int, default=20)
    ap.add_argument("--interval", type=float, default=1.0)
    a = ap.parse_args()
    run(a.events, a.batch_size, a.interval)
