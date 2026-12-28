set -eu
cd "$1"
"$PY" -m pytest backend/tests/test_{claim_rules,worker_supervision}.py -p no:cacheprovider -q --tb=line --show-capture=no --junitxml="../$1.xml" >"../$1.log" 2>&1
