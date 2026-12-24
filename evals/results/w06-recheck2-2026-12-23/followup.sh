#!/bin/bash
set -eu
: "${ROOT:?}" "${PY:?}" "${RELAY_TEST_POSTGRES_URL:?}"
cd "$ROOT"
"$PY" out/details.py > out/details.txt
cd head
"$PY" -m scripts.check_readme_claims > ../out/counts.txt
"$PY" -m pytest backend/tests -q --collect-only -p no:cacheprovider > ../collection.log
grep -E '\[postgres|tests collected' ../collection.log >> ../out/counts.txt
env -u RELAY_TEST_POSTGRES_URL "$PY" -m pytest backend/tests/test_{lease_clock,worker_supervision,parallel_accounting}.py -k postgres -q -rs -p no:cacheprovider > ../skips.log
grep -E '^SKIPPED|skipped,' ../skips.log >> ../out/counts.txt
PYTHONPATH=. "$PY" ../out/boundaries.py > ../out/boundaries.txt 2> ../boundary.log
cd ..
"$PY" out/interval_mutation.py > out/interval.txt
for side in head pre; do
 cd "$ROOT/$side"
 PYTHONPATH=. "$PY" ../out/locks.py "$side" > "../out/locks-$side.txt" 2> "../lock-$side.log"
 if [ "$side" = pre ]; then cp ../head/backend/tests/test_worker_supervision.py backend/tests/; fi
 cp ../out/probe_delayed.py backend/tests/test_review_delayed.py
 "$PY" -m pytest -p no:cacheprovider -q -s 'backend/tests/test_review_delayed.py::test_delayed_call[sqlite]' > "../delayed-$side.log" 2>&1
 grep -E '^B takeover|^A stops|^independent receiver|^1 passed' "../delayed-$side.log" > "../out/delayed-$side.txt"
done
cd "$ROOT/mut/M00"
prev=evals/results/w06-recheck-2026-12-21
PYTHONPATH=. "$PY" "$prev/load_inputs.py" > ../../out/settings.txt
PYTHONPATH=. "$PY" "$prev/sqlite_commit.py" > ../../out/sqlite.txt 2> ../../sqlite.log
cp evals/results/w06-review-2026-12-21/probe_cancel_wait.py backend/tests/test_review_cancel_wait.py
"$PY" -m pytest -q -s -p no:cacheprovider 'backend/tests/test_review_cancel_wait.py::test_cancel_lock[postgres]' > ../../cancel.log 2>&1
grep -E '^seconds from|^route status|^1 passed' ../../cancel.log > ../../out/cancel.txt
