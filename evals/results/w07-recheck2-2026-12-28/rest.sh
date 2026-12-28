set -eu
for tree in red head; do
 (cd "$tree" && "$PY" -m pytest backend/tests/test_{claim_rules,schema_migrations,worker_supervision}.py -p no:cacheprovider -q --tb=line --show-capture=no --junitxml="../$tree-rest.xml" -k 'heartbeat or wait_after or no_other_worker or cancel_route or lost_lease or sigterm_releases' >"../$tree-rest.log" 2>&1)
done
