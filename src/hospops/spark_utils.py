"""Spark session factory and logging helpers."""
from __future__ import annotations

import json
import logging
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from pyspark.sql import SparkSession

from . import config


def get_spark(app_name: str = "hospops", partitions: int | None = None) -> SparkSession:
    """Local Spark session sized for a laptop (2-4 cores, ~4 GB)."""
    spark = (
        SparkSession.builder.appName(app_name)
        .master("local[*]")
        .config("spark.sql.shuffle.partitions", partitions or config.SPARK_SHUFFLE_PARTITIONS)
        .config("spark.sql.session.timeZone", "UTC")
        .config("spark.driver.memory", "3g")
        .config("spark.hadoop.fs.defaultFS", "file:///")
        .config("spark.sql.adaptive.enabled", "true")
        # curated tables are full rebuilds: static overwrite removes stale partitions
        .config("spark.sql.sources.partitionOverwriteMode", "static")
        .config("spark.ui.showConsoleProgress", "false")
        .config("spark.sql.warehouse.dir", str(config.DATA / "spark-warehouse"))
        .getOrCreate()
    )
    spark.sparkContext.setLogLevel("ERROR")
    return spark


def get_logger(name: str = "hospops") -> logging.Logger:
    config.LOGS.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger(name)
    if logger.handlers:
        return logger
    logger.setLevel(logging.INFO)
    fmt = logging.Formatter("%(asctime)s | %(levelname)s | %(name)s | %(message)s")
    fh = logging.FileHandler(config.LOGS / f"pipeline_{datetime.now():%Y%m%d}.log")
    fh.setFormatter(fmt)
    sh = logging.StreamHandler()
    sh.setFormatter(fmt)
    logger.addHandler(fh)
    logger.addHandler(sh)
    return logger


@contextmanager
def stage(logger: logging.Logger, name: str, manifest: dict):
    """Time a pipeline stage, log start/end, and record status in the run manifest."""
    t0 = time.time()
    logger.info("STAGE START %s", name)
    try:
        yield
        manifest.setdefault("stages", {})[name] = {"status": "ok", "seconds": round(time.time() - t0, 2)}
        logger.info("STAGE OK %s (%.1fs)", name, time.time() - t0)
    except Exception as exc:  # recorded, then re-raised so the run fails loudly
        manifest.setdefault("stages", {})[name] = {"status": "failed", "error": str(exc)[:500]}
        logger.exception("STAGE FAILED %s", name)
        raise


def write_json(path: Path, obj: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, default=str))
