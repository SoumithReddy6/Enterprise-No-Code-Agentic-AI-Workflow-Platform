set -eu
for n in sources pause nesting; do
 for tree in old base head; do
    "$PY" -u "out/$n.py" "$tree" >"out/$n-$tree.txt" 2>"$n-$tree.err"
 done
done
for tree in base head; do
 for n in limit edges; do
   "$PY" -u "out/$n.py" "$tree" >"out/$n-$tree.txt" 2>"$n-$tree.err"
 done
done
for tree in base head; do
 PROBE_TREE="$tree" "$PY" -u out/second.py >"out/second-$tree.txt" 2>"second-$tree.err"
done
for n in fetch http_race optional space damage health locks markers; do
 "$PY" -u "out/$n.py" >"out/$n.txt" 2>"$n.err"
done
for tree in head variants/T09; do
 "$PY" -u out/t09.py "$tree" >"out/t09-${tree##*/}.txt" 2>"t09-${tree##*/}.err"
done
