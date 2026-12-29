# Every step runs alone, one after the other. Usage: serial.sh COPIES OUT REPO
# COPIES has three source copies, each with the final test files: head (6675090), base (a4a28e4) and fix.
C=$1; O=$2; R=$3; PY="$R/.venv/bin/python"; U=postgresql+psycopg://<user>:<password>@127.0.0.1:55433/relay
mkdir -p "$O"; F=backend/tests/test_agent_frame_restore.py; M=backend/tests/test_agent_memory_commit.py
step() { n=$1; shift; echo "$(date '+%H:%M:%S') start $n" >> "$O/order.txt"; "$@" > "$O/$n.txt" 2>&1; rc=$?; echo "$(date '+%H:%M:%S') end   $n exit $rc" >> "$O/order.txt"; }
suite() { cd "$C/fix"; PYTHONHASHSEED=$1 "$PY" -m pytest backend/tests -q -p no:cacheprovider --junitxml="$O/$2.xml"; }
some() { cd "$C/$1"; "$PY" -m pytest "${@:2}" -q -p no:cacheprovider --tb=line --show-capture=no -rfE; }
probes() { cd "$C/$1"; PYTHONPATH="$C/$1" "$PY" -m pytest "$C/probe/extra_probes.py" -q -p no:cacheprovider --tb=line --show-capture=no -rfE; }
export RELAY_TEST_POSTGRES_URL=$U DATA_DIR="$O/data"
step red-head some head $F $M
step red-base some base $F -k "def18 or two_equal"
step green some fix $F $M
step reviewer-probes-head probes head
step reviewer-probes-fix probes fix
unset DATA_DIR
for s in 0 1 2 3 4; do step seed-$s suite $s seed-$s; done
unset RELAY_TEST_POSTGRES_URL
step seed-0-no-postgres suite 0 seed-0-no-postgres
export DATA_DIR="$O/data"; cd "$C/fix"
step request-enforcement env MILESTONE_POSTGRES_URL=$U "$PY" -u -m scripts.scenarios.request_enforcement --out "$O/request-reviews"
step check-postgres env DATABASE_URL=$U AUTH_REGISTRATION_MODE=open "$PY" -m scripts.check_postgres
step gate "$PY" -u -m scripts.check_production_scenarios --all --out "$O/gate-run"
echo "$(date '+%H:%M:%S') all steps done" >> "$O/order.txt"
