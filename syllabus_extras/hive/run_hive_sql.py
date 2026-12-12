"""Run hospital_kpis.hql locally through Spark SQL (Hive-compatible DDL, local metastore)."""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from hospops import config  # noqa: E402
from pyspark.sql import SparkSession  # noqa: E402

spark = (SparkSession.builder.master("local[*]").appName("hospops-hive")
         .config("spark.hadoop.fs.defaultFS", "file:///")
         .config("spark.sql.warehouse.dir", str(config.DATA / "spark-warehouse"))
         .config("spark.driver.extraJavaOptions", f"-Dderby.system.home={config.DATA / 'metastore'}")
         .enableHiveSupport().getOrCreate())
spark.sparkContext.setLogLevel("ERROR")
sql = (Path(__file__).with_name("hospital_kpis.hql").read_text()
       .replace("${CURATED}", config.CURATED.as_uri()))
sql = re.sub(r"--.*", "", sql)
# Hive's EXTERNAL ... STORED AS PARQUET needs an explicit column list; Spark can infer it from the
# Parquet footer, so locally we translate to Spark's datasource DDL (same semantics: external, on files).
sql = re.sub(r"CREATE EXTERNAL TABLE (\w+)\s+STORED AS PARQUET", r"CREATE TABLE \1 USING PARQUET", sql)
for stmt in [s.strip() for s in sql.split(";") if s.strip()]:
    df = spark.sql(stmt)
    if stmt.upper().startswith("SELECT"):
        print("\n>>", " ".join(stmt.split())[:90], "...")
        df.show(12, truncate=False)
spark.stop()
