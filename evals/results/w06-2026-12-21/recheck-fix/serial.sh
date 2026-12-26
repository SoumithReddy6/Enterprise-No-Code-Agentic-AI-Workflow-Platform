#!/bin/bash
# W06 re-check fix: every heavy run, one at a time, in this order. Stops at the first failure.
set -u
S=<scratch folder>; BIN="<repository>/.venv/bin"; PY="$BIN/python"  # after/ is the snapshot, msrc/ is it without evals/results
PG=postgresql+psycopg://relay:relay_local@127.0.0.1:55433/relay
unset RELAY_LEASE_SECONDS DATABASE_URL
export DATA_DIR="$S/data"
step() { name=$1; shift; echo "$name start $(date -u +%H:%M:%S)"; "$@" > "$S/out/$name.txt" 2>&1; rc=$?; echo "$name exit $rc $(date -u +%H:%M:%S)"; [ $rc = 0 ] || exit $rc; }
cd "$S/after"
step mutants env RELAY_TEST_POSTGRES_URL=$PG "$PY" "$S/after/evals/results/w06-2026-12-21/mutants/mutants.py" "$S/msrc" "$S/mut" "$PY"
for s in 0 1 2 3 4; do step seed$s env PYTHONHASHSEED=$s RELAY_TEST_POSTGRES_URL=$PG "$PY" -m pytest backend/tests -q --junitxml="$S/out/seed$s.xml"; done
step postgres env MILESTONE_POSTGRES_URL=$PG "$PY" -u -m scripts.check_milestone_storage --out "$S/out/postgres" --checks postgres-migrations postgres-four-workers postgres-stale-lease postgres-sigkill-loop postgres-accounting-before-commit postgres-accounting-after-commit postgres-parallel-sigkill postgres-repeat-sigkill populated-downgrade
step enforcement env MILESTONE_POSTGRES_URL=$PG "$PY" -u -m scripts.scenarios.request_enforcement --out "$S/out/enforcement"
step gate "$PY" -u -m scripts.check_production_scenarios --all --out "$S/out/gate"
step ruff-format "$BIN/ruff" format --check backend/app
step ruff-check "$BIN/ruff" check backend/app
step mypy "$BIN/mypy"
step readme-claims "$PY" -m scripts.check_readme_claims
echo "all steps done $(date -u +%H:%M:%S)"
