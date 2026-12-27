set -e
"$PY" -u out/races.py >out/races.txt 2>races.err
"$PY" -u out/stops.py >out/stops.txt 2>stops.err
for what in head all_variants/M24 all_variants/M25; do
    "$PY" -u out/heart.py "$what" 2>>heart.err
done >out/heart.txt
