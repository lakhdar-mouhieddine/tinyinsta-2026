#!/bin/bash
N=$1
URL=$(gcloud app versions describe fixed$N --service default --format='value(versionUrl)')
mkdir -p raw/part2
for C in 1 2 4 8 16 32 64; do
  echo "== N=$N C=$C ($(date +%H:%M:%S))"
  TINY_PREFIX=base TINY_USERS=1000 TINY_LOG=raw/part2/n${N}_c${C}.csv \
    python -m locust -f bench/locustfile.py --headless -u $C -r $C -t 45s --only-summary --host $URL
done
