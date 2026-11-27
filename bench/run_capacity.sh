#!/bin/bash
# ./bench/run_capacity.sh VERSION OUTDIR
V=$1; OUT=$2
URL=$(gcloud app versions describe $V --service default --format='value(versionUrl)')
mkdir -p $OUT
for C in 1 2 4 8 16 32 64; do
  echo "== $V C=$C ($(date +%H:%M:%S))"
  TINY_PREFIX=base TINY_USERS=1000 TINY_LOG=$OUT/c${C}.csv \
    python -m locust -f bench/locustfile.py --headless -u $C -r $C -t 45s --only-summary --host $URL
done
