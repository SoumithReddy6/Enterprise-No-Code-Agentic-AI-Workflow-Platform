set -e
(cd head
 "$PY" -m scripts.check_readme_claims >../out/readme.txt
 "$PY" -m pytest backend/tests --collect-only -q -p no:cacheprovider > ../collected
 env -u RELAY_TEST_POSTGRES_URL "$PY" -m pytest backend/tests/test_{lease_clock,claim_rules,worker_supervision,parallel_accounting}.py -k postgres -q -p no:cacheprovider --tb=line >../skip.log
 tail -1 ../skip.log >>../out/readme.txt
)
"$PY" out/audit.py >out/audit.txt
"$PY" "$A/tools/interference.py" "$ROOT/base" >out/interference.txt
