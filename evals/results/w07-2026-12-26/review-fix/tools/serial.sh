#!/bin/bash
# W07 review fix: every heavy run, one at a time, in the order of the arguments. Stops at the first failure.
#   serial.sh T E BIN PART...
# T is the scratch folder: base/ is the parent, new/ the change, msrc/ the change without evals/results,
# red/ the parent with the changed test files. E is this evidence folder (absolute). BIN has the Python.
set -u
T=$1; E=$2; BIN=$3; PY="$BIN/python"; shift 3
PG=postgresql+psycopg://relay:relay_local@127.0.0.1:55433/relay
unset RELAY_LEASE_SECONDS RELAY_WORKER_SLOTS RELAY_MAX_CLAIM_ATTEMPTS RELAY_CLAIM_STRATEGY DATABASE_URL
export DATA_DIR="$T/data"; mkdir -p "$T/run"
step() { name=$1; shift; echo "$name start $(date -u +%H:%M:%S)"; "$@" > "$T/run/$name.txt" 2>&1; rc=$?; echo "$name exit $rc $(date -u +%H:%M:%S)"; [ $rc = 0 ] || exit $rc; }
cell() { tree=$1; side=$2; pass=$3; shift 3; cd "$T/$tree" && step "claims-$side-$pass" "$PY" "$E/../claims/claim_timing.py" --side "$side" --repeat "$pass" --out "$T/claims" --workers 16 "$@"; }
for part in "$@"; do case $part in
  red)  # Exit 1 is the expected result: the new tests fail on the parent.
    cd "$T/red" && step red bash -c 'RELAY_TEST_POSTGRES_URL=$1 "$0" -m pytest backend/tests/test_claim_rules.py backend/tests/test_worker_supervision.py backend/tests/test_schema_migrations.py -q -p no:cacheprovider --tb=line --show-capture=no --junitxml="$2/run/red.xml"; [ $? = 1 ]' "$PY" "$PG" "$T";;
  claims)  # 16 workers. The order of the sides changes in each pass.
    cell base before-skip 1 --strategy skip_locked; cell new after-skip 1 --strategy skip_locked; cell base before-cas 1 --strategy cas; cell new after-cas 1 --strategy cas
    cell new after-cas 2 --strategy cas; cell base before-cas 2 --strategy cas; cell new after-skip 2 --strategy skip_locked; cell base before-skip 2 --strategy skip_locked
    cell base before-skip 3 --strategy skip_locked; cell new after-cas 3 --strategy cas; cell new after-skip 3 --strategy skip_locked; cell base before-cas 3 --strategy cas;;
  mutants) cd "$T/new" && step mutants env RELAY_TEST_POSTGRES_URL=$PG "$PY" "$E/mutants/mutants.py" "$T/msrc" "$T/mut" "$PY";;
  suite) cd "$T/new"
    for s in 0 1 2 3 4; do step "new-$s" env PYTHONHASHSEED=$s RELAY_TEST_POSTGRES_URL=$PG "$PY" -m pytest backend/tests -q -p no:cacheprovider --junitxml="$T/run/new-$s.xml"; done;;
  storage) cd "$T/new" && step storage env MILESTONE_POSTGRES_URL=$PG "$PY" -u -m scripts.check_milestone_storage --out "$T/storage" --checks \
      postgres-migrations postgres-four-workers postgres-stale-lease postgres-sigkill-loop postgres-poison-run sigterm-release postgres-clock-skew \
      populated-downgrade sqlite-accounting-before-commit sqlite-accounting-after-commit postgres-accounting-before-commit \
      postgres-accounting-after-commit sqlite-parallel-sigkill postgres-parallel-sigkill sqlite-repeat-sigkill postgres-repeat-sigkill;;
  enforcement) cd "$T/new" && step enforcement env MILESTONE_POSTGRES_URL=$PG "$PY" -u -m scripts.scenarios.request_enforcement --out "$T/enforcement";;
  check_postgres) cd "$T/new" && step check_postgres env DATABASE_URL=$PG AUTH_REGISTRATION_MODE=open "$PY" -u -m scripts.check_postgres;;
  gate) cd "$T/new" && step gate "$PY" -u -m scripts.check_production_scenarios --all --out "$T/gate";;
esac; done
echo "all steps done $(date -u +%H:%M:%S)"
