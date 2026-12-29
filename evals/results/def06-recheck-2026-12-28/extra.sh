set -eu
tree=$1
shift
cd "$tree"
export PYTHONPATH="$ROOT/$tree"
"$PY" -m pytest ../out/extra_probes.py -v -o junit_logging=system-out -p no:cacheprovider --disable-warnings --tb=short --junitxml="../$tree-extra.xml" "$@"
