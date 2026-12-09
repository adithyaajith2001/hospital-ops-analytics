#!/usr/bin/env bash
# Simulates map -> shuffle/sort -> reduce with Unix pipes (no cluster needed).
cd "$(dirname "$0")"
echo -e "service_line\tencounters\tmean_los\tlong_stay_rate"
cat ../../data/raw/encounters*.csv | python3 mapper.py | sort -t$'\t' -k1,1 | python3 reducer.py
# On a cluster:
# hadoop jar $HADOOP_HOME/share/hadoop/tools/lib/hadoop-streaming-*.jar \
#   -files mapper.py,reducer.py -mapper mapper.py -reducer reducer.py \
#   -input /user/$USER/hospops/raw/encounters.csv -output /user/$USER/hospops/mr_los
