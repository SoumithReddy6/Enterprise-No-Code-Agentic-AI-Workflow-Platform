# Each seed runs alone, one after the other. Usage: seed.sh COPY OUT PYTHON SEEDS...
C=$1; O=$2; PY=$3; shift 3; export DATA_DIR="$O/data"
[ "$PG" = no ] || export RELAY_TEST_POSTGRES_URL=postgresql+psycopg://<user>:<password>@127.0.0.1:55433/relay
for s in "$@"; do n=seed-$s; [ "$PG" = no ] && n=$n-no-postgres
echo "$(date '+%H:%M:%S') start $n" >> "$O/order.txt"
(cd "$C" && PYTHONHASHSEED=$s "$PY" -m pytest backend/tests -q -p no:cacheprovider --junitxml="$O/$n.xml" > "$O/$n.txt" 2>&1); rc=$?
echo "$(date '+%H:%M:%S') end   $n exit $rc" >> "$O/order.txt"; echo "$n exit $rc: $(tail -1 "$O/$n.txt")"; done
