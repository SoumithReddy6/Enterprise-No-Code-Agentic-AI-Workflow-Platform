# Every step runs alone, one after the other. Usage: serial.sh COPIES OUT REPO
C=$1; O=$2; R=$3; PY="$R/.venv/bin/python"; U=postgresql+psycopg://<user>:<password>@127.0.0.1:55433/relay
mkdir -p "$O"; T=backend/tests/test_agent_memory_commit.py
step() { n=$1; shift; echo "$(date '+%H:%M:%S') start $n" >> "$O/order.txt"; "$@" > "$O/$n.txt" 2>&1; rc=$?; echo "$(date '+%H:%M:%S') end   $n exit $rc" >> "$O/order.txt"; }
suite() { cd "$C/fix"; PYTHONHASHSEED=$1 "$PY" -m pytest backend/tests -q -p no:cacheprovider --junitxml="$O/$2.xml"; }
one() { cd "$C/$1"; "$PY" -m pytest $T -q -p no:cacheprovider --tb=line --show-capture=no; }
mut() { cd "$C/fix"; "$PY" "$R/evals/results/def06-2026-12-28/mutants/mutants.py" "$C/fix" "$O/$1" "$PY" "${@:2}"; }
pg() { cd "$C/fix"; env MILESTONE_POSTGRES_URL=$U "$PY" -u -m "$@"; }
export RELAY_TEST_POSTGRES_URL=$U
step red one parent
step green one fix
step mutants-a mut mutants-a M00 M01-own-commit-after-the-checkpoint M02-own-transaction-before-the-fence M03-same-transaction-before-the-fence M04-tenant-of-the-run-ignored M05-key-stays-in-the-event M06-no-row-lock M07-plain-insert M08-keys-not-sorted M09-global-lock-in-the-fence M10-settle-frame-without-entries M11-pause-frame-without-entries
step mutants-b mut mutants-b M12-frame-entries-not-restored M13-unsaved-entries-not-read M14-callers-unsaved-entries-dropped M15-own-unsaved-entries-dropped M16-specialist-entries-dropped M17-key-stays-in-the-specialist-event M18-step-entries-dropped M19-key-stays-in-the-checkpoint M20-every-node-may-return-the-key M21-item-entries-dropped M22-key-stays-in-the-item-event M23-entries-kept-when-the-agent-fails M00-end
for s in 1 2 3 4; do step seed-$s suite $s seed-$s; done
unset RELAY_TEST_POSTGRES_URL
step seed-0-no-postgres suite 0 seed-0-no-postgres
export DATA_DIR="$O/data"
step request-enforcement pg scripts.scenarios.request_enforcement --out "$O/request-reviews"
step check-postgres env DATABASE_URL=$U AUTH_REGISTRATION_MODE=open bash -c "cd '$C/fix' && '$PY' -m scripts.check_postgres"
step checks-a pg scripts.check_milestone_storage --out "$O/checks-a" --checks postgres-migrations postgres-four-workers postgres-stale-lease postgres-sigkill-loop postgres-poison-run sigterm-release postgres-clock-skew
step checks-b pg scripts.check_milestone_storage --out "$O/checks-b" --checks populated-downgrade postgres-accounting-before-commit postgres-accounting-after-commit postgres-parallel-sigkill postgres-repeat-sigkill
echo "$(date '+%H:%M:%S') all steps done" >> "$O/order.txt"
