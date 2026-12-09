#!/usr/bin/env bash
# Unit 2 (HDFS/YARN): load the raw layer into HDFS on the lab cluster (or a single-node Hadoop).
# The laptop pipeline uses the local filesystem; this script shows the HDFS equivalent.
set -euo pipefail
BASE=/user/$USER/hospops
hdfs dfs -mkdir -p $BASE/raw $BASE/validated $BASE/curated
hdfs dfs -put -f ../../data/raw/*.csv $BASE/raw/
hdfs dfs -setrep -w 2 $BASE/raw                 # replication factor (fault tolerance)
hdfs dfs -chmod -R 750 $BASE                     # owner+group only (privacy)
hdfs dfs -ls -h $BASE/raw
hdfs fsck $BASE/raw -files -blocks -locations | head -40   # see block placement across DataNodes
# Run the Spark pipeline on YARN instead of local mode:
#   spark-submit --master yarn --deploy-mode client --num-executors 2 --executor-memory 2g \
#     --conf spark.sql.shuffle.partitions=16 src/hospops/pipeline.py
# with HOSPOPS_DATA=hdfs:///user/$USER/hospops
