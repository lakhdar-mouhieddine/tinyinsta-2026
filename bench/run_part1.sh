#!/bin/bash
URL=$(gcloud app versions describe fixed1 --service default --format='value(versionUrl)')
mkdir -p raw/part1
run() {
  echo "== $1 ($(date +%H:%M:%S))"
  curl -s "$URL/api/timeline?user=$1_u00000" > /dev/null
  TINY_PREFIX=$1 TINY_USERS=$2 TINY_LOG=raw/part1/$1.csv \
    python -m locust -f bench/locustfile.py --headless -u 1 -r 1 -t 30s --only-summary --host $URL
}
run u100 100
run base 1000
run u10000 10000
run p10 100
run p100 100
run p1000 100
for f in $(seq 5 5 100); do run $(printf 'f%02d' $f) 120; done
