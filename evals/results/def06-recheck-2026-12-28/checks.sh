set -eu
unset RELAY_TEST_POSTGRES_URL MILESTONE_POSTGRES_URL
for t in head base; do
 (cd "$t"
 echo "$t"
 "$PY" -m scripts.check_readme_claims
 "$PY" -m pytest backend/tests -p no:cacheprovider --collect-only -q >"../$t.collect"
 tail -1 "../$t.collect"
 for i in 1 2 3 4 5; do
   PYTHONHASHSEED=3 "$PY" -m pytest backend/tests/test_sandbox.py -q -p no:cacheprovider -k healthy --durations=2 --disable-warnings >"../sandbox-$t-$i.log"
   grep -E 'call +backend/tests/|2 passed,' "../sandbox-$t-$i.log"
 done)
done
cd head
"$PY" -m pytest backend/tests/test_agent_write_resume.py backend/tests/defects backend/tests/test_platform_integration.py::test_memory_is_workspace_scoped_and_bounded -p no:cacheprovider -q --disable-warnings --tb=line
"$PY" -m pytest backend/tests -p no:cacheprovider -k 'postgres and (test_agent_frame_restore or test_lease_clock or test_claim_rules or test_worker_supervision or test_parallel_accounting or test_schema_migrations or test_agent_memory_commit)' -q --tb=line --disable-warnings
