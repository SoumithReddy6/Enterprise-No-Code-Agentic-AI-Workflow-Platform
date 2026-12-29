set -eu
for tree in red head; do
 rc=0
 (cd "$tree"; "$PY" -m pytest backend/tests/test_agent_memory_commit.py -q -p no:cacheprovider --tb=line --show-capture=no --junitxml="../$tree.xml" >"../$tree.log" 2>&1) || rc=$?
 echo "$tree exit $rc"; tail -1 "$tree.log"
 if test "$tree" = red; then test "$rc" = 1; else test "$rc" = 0; fi
done
