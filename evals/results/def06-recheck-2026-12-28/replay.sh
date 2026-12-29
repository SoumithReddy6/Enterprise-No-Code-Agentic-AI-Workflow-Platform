set -eu
for tree in base head; do
  rc=0
  bash out/extra.sh "$tree" >"$tree-extra.log" 2>&1 || rc=$?
  echo "$tree reviewer exit $rc"; tail -1 "$tree-extra.log"
done
"$PY" out/summary.py base head >out/extra.txt
for tree in red prior head; do
 args=(backend/tests/test_agent_frame_restore.py backend/tests/test_agent_memory_commit.py)
 if test "$tree" = prior; then args=(backend/tests/test_agent_frame_restore.py -k 'def18 or two_equal'); fi
 rc=0
 (cd "$tree"; "$PY" -m pytest "${args[@]}" -p no:cacheprovider -q --tb=line --show-capture=no --junitxml="../$tree.xml") >"$tree.log" 2>&1 || rc=$?
 echo "$tree submitted exit $rc"; tail -1 "$tree.log"
done
