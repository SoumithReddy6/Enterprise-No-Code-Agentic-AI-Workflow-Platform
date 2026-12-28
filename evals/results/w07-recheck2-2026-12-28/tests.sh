set -eu
cd "$1"
"$PY" -m pytest backend/tests/test_{claim_rules,schema_migrations,worker_supervision}.py -p no:cacheprovider -q --tb=line --show-capture=no --junitxml="../$1.xml" -k 'not heartbeat and not wait_after and not no_other_worker and not cancel_route and not lost_lease and not sigterm_releases' >../"$1.log" 2>&1
