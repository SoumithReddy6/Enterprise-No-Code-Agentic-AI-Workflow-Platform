set -eu
python=../env/bin/python
for v in 6.21.4 7.2.0 7.4.2; do
 PYTHONPATH=../$v $python "$E/tools/extract_three.py" . "../$v.json"
done
for v in 6.21.4 7.2.0; do
 $python "$E/tools/extract_diff.py" "../$v.json" ../7.4.2.json | grep '^=='
done
$python -m pytest backend/tests/test_pdf_extract.py --cov=backend/app --cov-branch --cov-report= -q --tb=line
rc=0
PYTHONTRACEMALLOC=1 $python -m pytest backend/tests/test_pdf_extract.py -q --tb=line -p no:cacheprovider >../trace 2>&1 || rc=$?
echo "tracing enabled exit=$rc"
grep -E '^E |passed|failed' ../trace
