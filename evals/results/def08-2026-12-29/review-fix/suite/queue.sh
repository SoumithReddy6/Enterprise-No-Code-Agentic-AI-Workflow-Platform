# The long runs of the review fix, one after the other. Usage: queue.sh COPY OUT REPO   (COPY is a clean committed copy)
# <user> and <password> are placeholders for the dev credentials of compose.yaml. Put them in before a run.
C=$1; O=$2; R=$3; PY="$R/.venv/bin/python"; U=postgresql+psycopg://<user>:<password>@127.0.0.1:55433/relay
mkdir -p "$O"; export DATA_DIR="$O/data"; cd "$C"
step() { n=$1; shift; echo "$(date '+%H:%M:%S') start $n" >> "$O/order.txt"; "$@" > "$O/$n.txt" 2>&1; rc=$?; echo "$(date '+%H:%M:%S') end   $n exit $rc" >> "$O/order.txt"; return $rc; }
step mutants "$PY" -u "$R/evals/results/def08-2026-12-29/review-fix/mutants/mutants.py" "$C" "$O/mw" "$PY" || { echo "a mutant row is INVALID: stopped"; exit 1; }
docker run -d --rm --name relay-pg-throwaway -e POSTGRES_DB=relay -e POSTGRES_USER=<user> -e POSTGRES_PASSWORD=<password> -p 127.0.0.1:55433:5432 postgres:17-alpine > /dev/null
until docker exec relay-pg-throwaway pg_isready -U relay -q; do sleep 1; done; sleep 2
for s in 0 1 2 3 4; do step seed-$s env PYTHONHASHSEED=$s RELAY_TEST_POSTGRES_URL=$U "$PY" -m pytest backend/tests -q -p no:cacheprovider --junitxml="$O/seed-$s.xml"; done
step request-enforcement env MILESTONE_POSTGRES_URL=$U "$PY" -u -m scripts.scenarios.request_enforcement --out "$O/request-enforcement"
docker stop relay-pg-throwaway > /dev/null
cp -Rc "$R/frontend/node_modules" "$C/frontend/node_modules"
step gate "$PY" -u -m scripts.check_production_scenarios --all --out "$O/gate-run"
echo "$(date '+%H:%M:%S') all steps done" >> "$O/order.txt"
