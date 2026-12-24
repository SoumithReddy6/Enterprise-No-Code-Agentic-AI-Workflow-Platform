#!/bin/zsh
# Serial: parent and new tree for each seed, one run at a time.
S=$1; export RELAY_TEST_POSTGRES_URL=postgresql+psycopg://relay:relay_local@127.0.0.1:55433/relay
for seed in 0 1 2 3 4; do for t in base new; do
  v=after; [ $t = base ] && v=before
  cd $S/$t; start=$(date +%s)
  PYTHONHASHSEED=$seed ../venv-$v/bin/python -m pytest backend/tests -q -p no:cacheprovider --junitxml=$S/suite/$t-$seed.xml > $S/suite/$t-$seed.txt 2>&1
  code=$?; echo "$t seed $seed exit $code $(( $(date +%s) - start ))s $(tail -1 $S/suite/$t-$seed.txt)" | tee -a $S/suite/progress.txt
  [ $code = 0 ] || exit 1
done; done
