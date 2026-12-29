#!/bin/bash
# The Switch browser test file, ten complete runs one after the other. Stops at the first failure.
#   ten_times.sh <scratch copy>/frontend
cd "$1" || exit 1
for i in 1 2 3 4 5 6 7 8 9 10; do
  out=$(FORCE_COLOR=0 npx --no-install playwright test switch.spec.ts --reporter=list 2>&1); rc=$?
  echo "run $i: exit $rc | $(grep -E '^ +[0-9]+ (passed|failed|skipped|flaky)' <<<"$out" | xargs) | $(grep 'fifteen cases' <<<"$out" | head -1 | xargs)"
  [ $rc = 0 ] || { echo "$out" | grep -v "Couldn't create edge" | tail -40; exit 1; }
done
echo "ten runs passed"
