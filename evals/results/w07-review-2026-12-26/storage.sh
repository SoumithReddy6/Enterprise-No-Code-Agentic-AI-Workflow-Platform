set -e
cp head/scripts/check_milestone_storage.py red/scripts/
cp head/scripts/scenarios/milestone_worker.py red/scripts/scenarios/
for tree in red head all_variants/M02; do
  if [ "$tree" = all_variants/M02 ]; then
    (cd "$tree"; "$PY" "$ROOT/out/storage.py" clock_skew)
  else
    (cd "$tree"; "$PY" "$ROOT/out/storage.py" poison_run sigterm_release clock_skew)
  fi
done
