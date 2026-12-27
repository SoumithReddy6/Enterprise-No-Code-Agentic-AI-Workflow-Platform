for tree in red head; do
 (cd "$tree"; "$PY" -m pytest backend/tests/test_{claim_rules,schema_migrations,worker_supervision}.py -p no:cacheprovider -q --tb=line --show-capture=no --junitxml="../$tree.xml" -k 'not heartbeat and not wait_after and not no_other_worker and not cancel_route and not lost_lease and not sigterm_releases' >../"$tree.log" 2>&1; echo "$tree exit $?"; tail -1 ../"$tree.log")
done
