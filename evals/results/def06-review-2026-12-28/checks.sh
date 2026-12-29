set -eu
for tree in base head; do
  echo "$tree"
  (cd "$tree"
   "$PY" -m scripts.check_readme_claims
   "$PY" -m pytest backend/tests --collect-only -q -p no:cacheprovider >"../$tree.collect"
   tail -1 "../$tree.collect")
done
cd head
"$PY" -m pytest backend/tests/test_platform_integration.py::test_memory_is_workspace_scoped_and_bounded backend/tests/defects -q --tb=line -p no:cacheprovider --disable-warnings
unset RELAY_TEST_POSTGRES_URL MILESTONE_POSTGRES_URL
"$PY" -m pytest backend/tests -k 'postgres and (test_lease_clock or test_claim_rules or test_worker_supervision or test_parallel_accounting or test_schema_migrations or test_agent_memory_commit)' -q --tb=line -p no:cacheprovider --disable-warnings
cd ..
"$PY" - <<'PY'
from pathlib import Path
def ids(t):
    return {i for i in Path(t+'.collect').read_text().splitlines() if i.startswith('backend/tests/') and '::' in i}
a,b=map(ids,('base','head'))
assert len(a)==2697 and len(b)==2732
assert len(a-b)==1 and len(b-a)==36
print('Removed IDs',sorted(a-b))
print('Added IDs',len(b-a),'in',sorted({i.split('::')[0] for i in b-a}))
PY
