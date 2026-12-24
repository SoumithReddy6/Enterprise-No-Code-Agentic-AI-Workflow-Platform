#!/bin/bash
set -eu
: "${ROOT:?}" "${PY:?}" "${RELAY_TEST_POSTGRES_URL:?}"
cd "$ROOT"
cp head/backend/tests/test_{lease_clock,worker_supervision,load_harness}.py base/backend/tests/
for side in base head; do
 cd "$ROOT/$side"
 rc=0
 "$PY" -m pytest backend/tests/test_{lease_clock,worker_supervision,load_harness}.py -q -v -p no:cacheprovider --tb=line --show-capture=no -k 'waits or interval or used_most or invalid_lease' --junitxml="../$side.xml" > "../$side.log" 2>&1 || rc=$?
 echo "$side exit $rc"
 tail -1 "../$side.log"
done
