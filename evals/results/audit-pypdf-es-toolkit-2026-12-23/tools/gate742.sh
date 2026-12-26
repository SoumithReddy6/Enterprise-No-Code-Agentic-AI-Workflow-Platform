#!/bin/zsh
S=$1; cd $S/new; ../venv-742/bin/python -u -m scripts.check_production_scenarios --all --out $S/gate742 > $S/gate742-console.txt 2>&1; echo "deployed gate exit $?"
