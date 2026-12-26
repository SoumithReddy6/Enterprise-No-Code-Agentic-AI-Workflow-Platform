#!/bin/zsh
# The new tree at PYTHONHASHSEED 0-4, one run at a time. The parent runs were saved before.
S=$1; export RELAY_TEST_POSTGRES_URL=postgresql+psycopg://relay:relay_local@127.0.0.1:55433/relay
cd $S/new
for seed in 0 1 2 3 4; do
  start=$(date +%s)
  PYTHONHASHSEED=$seed ../venv-742/bin/python -m pytest backend/tests -q -p no:cacheprovider --junitxml=$S/suite742/new-$seed.xml > $S/suite742/new-$seed.txt 2>&1
  code=$?; echo "new seed $seed exit $code $(( $(date +%s) - start ))s $(tail -1 $S/suite742/new-$seed.txt)" | tee -a $S/suite742/progress.txt
  [ $code = 0 ] || exit 1
done
