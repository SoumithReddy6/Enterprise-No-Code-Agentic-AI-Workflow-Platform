set -eu
cd head
PYTHONPATH="$ROOT/head" "$PY" -m pytest ../out/normal_retry.py -q --tb=short --show-capture=no -p no:cacheprovider -o junit_logging=system-out --junitxml=../normal-edges.xml
