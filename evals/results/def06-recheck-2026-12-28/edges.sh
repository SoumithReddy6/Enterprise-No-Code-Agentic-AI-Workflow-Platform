set -eu
t=$1
shift
cd "$t"
PYTHONPATH="$ROOT/$t" "$PY" -m pytest ../out/edges.py -p no:cacheprovider --tb=short --show-capture=no -q -o junit_logging=system-out --junitxml="../$t-edges.xml" "$@"
