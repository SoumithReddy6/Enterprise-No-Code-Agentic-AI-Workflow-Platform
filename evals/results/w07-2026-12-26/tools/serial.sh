#!/bin/bash
# W07: every heavy run, one at a time, in this order. Stops at the first failure.
# S is the scratch folder: base/ is the parent, new/ is the change, msrc/ is the change without
# evals/results (each a git archive form in a throwaway repository). E is this evidence folder.
set -u
S=$1; E=$2; BIN=$3; PY="$BIN/python"; shift 3
PG=postgresql+psycopg://relay:relay_local@127.0.0.1:55433/relay
unset RELAY_LEASE_SECONDS RELAY_WORKER_SLOTS RELAY_MAX_CLAIM_ATTEMPTS RELAY_CLAIM_STRATEGY DATABASE_URL
export DATA_DIR="$S/data"; mkdir -p "$S/run"
step() { name=$1; shift; echo "$name start $(date -u +%H:%M:%S)"; "$@" > "$S/run/$name.txt" 2>&1; rc=$?; echo "$name exit $rc $(date -u +%H:%M:%S)"; [ $rc = 0 ] || exit $rc; }
cell() { tree=$1; side=$2; pass=$3; shift 3; cd "$S/$tree" && step "claims-$side-$pass" "$PY" "$E/claims/claim_timing.py" --side "$side" --repeat "$pass" --out "$S/claims" "$@"; }
for part in "$@"; do case $part in
  claims)  # The sides alternate in one session (decision A); the order changes in each pass.
    cell base before 1; cell new cas 1 --strategy cas; cell new skip 1 --strategy skip_locked
    cell new skip 2 --strategy skip_locked; cell new cas 2 --strategy cas; cell base before 2
    cell new cas 3 --strategy cas; cell base before 3; cell new skip 3 --strategy skip_locked
    cell base idle-before 1 --workers 4,16 --idle-seconds 30; cell new idle-after 1 --workers 4,16 --idle-seconds 30;;
  mutants) cd "$S/new" && step mutants env RELAY_TEST_POSTGRES_URL=$PG "$PY" "$E/mutants/mutants.py" "$S/msrc" "$S/mut" "$PY";;
  suite-new|suite-base) tree=${part#suite-}; cd "$S/$tree"
    for s in 0 1 2 3 4; do step "$tree-$s" env PYTHONHASHSEED=$s RELAY_TEST_POSTGRES_URL=$PG "$PY" -m pytest backend/tests -q -p no:cacheprovider --junitxml="$S/run/$tree-$s.xml"; done;;
  storage) cd "$S/new" && step storage env MILESTONE_POSTGRES_URL=$PG "$PY" -u -m scripts.check_milestone_storage --out "$S/storage" --checks \
      postgres-migrations postgres-four-workers postgres-stale-lease postgres-sigkill-loop postgres-poison-run sigterm-release postgres-clock-skew \
      populated-downgrade sqlite-accounting-before-commit sqlite-accounting-after-commit postgres-accounting-before-commit \
      postgres-accounting-after-commit sqlite-parallel-sigkill postgres-parallel-sigkill sqlite-repeat-sigkill postgres-repeat-sigkill;;
  gate) cd "$S/new" && step gate "$PY" -u -m scripts.check_production_scenarios --all --out "$S/gate";;
esac; done
echo "all steps done $(date -u +%H:%M:%S)"
