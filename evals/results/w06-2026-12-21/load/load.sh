#!/bin/bash
# One pass is the card's four cells, once. The sides alternate in one session (decision A).
S=$1; PY=$2; mkdir -p "$S/load"
run() { side=$1; n=$2; shift 2; (cd "$S/$side" && "$PY" -u -m scripts.load.run --db postgres --idle-seconds 0 --repeats 1 --out "$S/load/$side-$n" "$@"); }
date
run before beat --workers 4 --workflow w3 --latency-ms 30000 --runs 16
run after beat --workers 4 --workflow w3 --latency-ms 30000 --runs 16
for p in before:1 after:1 after:2 before:2 before:3 after:3; do
  echo "== $p"; run ${p%:*} ${p#*:} --workers 4,16 --workflow w3,w20 --latency-ms 0
done
date
