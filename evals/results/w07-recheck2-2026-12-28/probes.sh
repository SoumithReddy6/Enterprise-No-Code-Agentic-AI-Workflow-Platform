set -eu
for tree in old w07 base head; do
  "$PY" -u out/edges.py "$tree" >"out/$tree-edges.txt" 2>"$tree-edges.err" || echo "check $tree"
done
for n in rollback verification faults damage sweep health markers stale locks stop payload space snapshot prior optional; do
  "$PY" -u out/$n.py >out/$n.txt 2>$n.err || echo "check $n"
done
