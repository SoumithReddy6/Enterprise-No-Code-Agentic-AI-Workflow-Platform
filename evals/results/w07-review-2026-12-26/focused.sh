set -u
for side in red head; do
(cd "$side"; "$PY" -m pytest backend/tests/test_{claim_rules,lease_clock,auth,worker_supervision,schema_migrations,load_harness}.py -q -p no:cacheprovider --tb=line --junitxml="../$side.xml" -k 'not heartbeat_error and not heartbeat_interval and not no_other_worker and not wait_after and not cancel_route and not lost_lease_stops and not waits_for_the_row and not whose_commit_waits' > "../$side.log" 2>&1; echo "$side exit $?"; tail -1 "../$side.log")
done
