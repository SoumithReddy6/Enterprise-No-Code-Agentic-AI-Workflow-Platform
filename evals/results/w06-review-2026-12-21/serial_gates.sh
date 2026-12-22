#!/bin/bash
# From scratch root. PY is an absolute path to the isolated Python.
set -eu
: "${PY:?}" "${RELAY_TEST_POSTGRES_URL:?}" "${MILESTONE_POSTGRES_URL:?}"
root=$PWD
cd mut/collect
"$PY" - <<'PY'
from sqlalchemy.engine import make_url
import os
for name in ('RELAY_TEST_POSTGRES_URL','MILESTONE_POSTGRES_URL'):
    u = make_url(os.environ[name])
    assert u.host=='127.0.0.1' and u.port==55433
PY
for seed in 0 1 2 3 4; do
  log="$root/seed$seed.log"
  echo "seed $seed start $(date -u)"
  rc=0
  PYTHONHASHSEED=$seed DATA_DIR="$root/data-$seed" "$PY" -m pytest backend/tests -q --durations=5 --junitxml="$root/seed$seed.xml" > "$log" 2>&1 || rc=$?
  tail -1 "$log"
  echo "seed $seed exit $rc $(date -u)"
done
rc=0
DATA_DIR="$root/data-milestone" "$PY" -u -m scripts.check_milestone_storage --out "$root/pg-all" --checks postgres-migrations postgres-four-workers postgres-stale-lease postgres-sigkill-loop postgres-accounting-before-commit postgres-accounting-after-commit postgres-parallel-sigkill postgres-repeat-sigkill populated-downgrade > "$root/pg-all.log" 2>&1 || rc=$?
echo "postgres exit $rc $(date -u)"
