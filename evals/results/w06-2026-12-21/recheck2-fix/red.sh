#!/bin/bash
# W06 second re-check, R9: the red evidence. The new case passes on 4cf4cae, so the red run is on mutant M23.
# Usage, from the repository root: red.sh SCRATCH PYTHON   (SCRATCH is empty; RELAY_TEST_POSTGRES_URL is a throwaway)
set -eu
S=$1; PY=$2; NEW=backend/tests/test_worker_supervision.py; CASE=test_the_wait_after_a_heartbeat_is_only_the_rest_of_the_interval
export PYTHONDONTWRITEBYTECODE=1
for side in parent m23; do mkdir -p "$S/$side"; git archive 4cf4cae -- . ':(exclude)evals/results' | tar -x -C "$S/$side"; done
"$PY" - "$S/m23/backend/app/worker.py" <<'PATCH'
import pathlib, sys
p = pathlib.Path(sys.argv[1]); t = p.read_text(); old = 'timeout=max(0.0, due - time.monotonic())'
assert t.count(old) == 1
p.write_text(t.replace(old, 'timeout=0.0 if time.monotonic() >= due else due - beat_started'))
PATCH
run() { echo "## $1"; dir=$2; shift 2; (cd "$S/$dir" && "$PY" -m pytest "$@" -v --tb=line --show-capture=no -p no:cacheprovider 2>&1 | grep -E ' (PASSED|FAILED|SKIPPED|ERROR) |^E  |AssertionError|passed|failed' || true); }
run 'M23 with the tests of 4cf4cae: it survives' m23 backend/tests/test_lease_clock.py $NEW
cp $NEW "$S/m23/$NEW"; cp $NEW "$S/parent/$NEW"
run 'M23 with the new case' m23 $NEW -k $CASE
run '4cf4cae with the new case' parent $NEW -k $CASE
