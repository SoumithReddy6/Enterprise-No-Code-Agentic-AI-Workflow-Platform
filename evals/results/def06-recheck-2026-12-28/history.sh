set -eu
for tree in 021517e b2a7101 f3771b3 prior head; do
 (cd "$tree"; PYTHONPATH="$ROOT/$tree" "$PY" ../out/history.py) >"$tree.json"
done
