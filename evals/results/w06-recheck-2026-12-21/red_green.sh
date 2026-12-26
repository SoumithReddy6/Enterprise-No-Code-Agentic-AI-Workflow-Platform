#!/bin/bash
set -eu
: "${PY:?}" "${ROOT:?}" "${RELAY_TEST_POSTGRES_URL:?}"
cd "$ROOT/base"
export RELAY_LEASE_SECONDS=6
rc=0
"$PY" -m pytest -q --tb=line -p no:cacheprovider backend/tests/test_worker_supervision.py::test_heartbeat_interval_is_a_third_of_the_lease --junitxml=../old.xml > ../old.log 2>&1 || rc=$?
echo "parent old interval exit $rc"
for name in test_lease_clock test_load_harness test_worker_supervision; do
 cp "../head/backend/tests/$name.py" "backend/tests/$name.py"
done
for side in base head; do
 cd "$ROOT/$side"
 rc=0
 "$PY" -m pytest -q --tb=line -p no:cacheprovider backend/tests/test_{lease_clock,worker_supervision,load_harness}.py -k 'heartbeat_that_waits or report_records_the_effective or heartbeat_interval_is_a_third' --junitxml="../$side.xml" > "../$side.log" 2>&1 || rc=$?
 echo "$side exit $rc"
 tail -1 "../$side.log"
done
