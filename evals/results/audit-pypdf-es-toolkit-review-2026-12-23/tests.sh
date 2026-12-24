set -eu
for v in 6.21.4 7.2.0 7.4.2; do
  dir=tree; if [ "$v" = 6.21.4 ]; then dir=parent; fi
  cd "$D/$dir"
  export PYTHONPATH="$D/$v:$PWD"
  "$P" -c 'import pypdf,sys; print(sys.version, pypdf.__version__)'
  rc=0
  "$P" -m pytest backend/tests/test_pdf_extract.py -v --tb=line -p no:cacheprovider > "$D/log" 2>&1 || rc=$?
  grep -E '::test_|AssertionError:|passed|failed|ERROR' "$D/log" | sed 's@^.*/backend/tests/@backend/tests/@'
  echo exit=$rc
done
