#!/bin/zsh
# The new tree at PYTHONHASHSEED 0-4 with PostgreSQL on 55433, one run at a time (the suite has timing tests).
#   seeds.sh <source tree> <python> <output directory>
export RELAY_TEST_POSTGRES_URL=postgresql+psycopg://relay:relay_local@127.0.0.1:55433/relay
cd $1
for seed in 0 1 2 3 4; do
  start=$(date +%s)
  PYTHONHASHSEED=$seed $2 -m pytest backend/tests -q -p no:cacheprovider --junitxml=$3/new-$seed.xml > $3/new-$seed.txt 2>&1
  code=$?; echo "new seed $seed exit $code $(( $(date +%s) - start ))s $(tail -1 $3/new-$seed.txt)" | tee -a $3/progress.txt
  [ $code = 0 ] || exit 1
done
