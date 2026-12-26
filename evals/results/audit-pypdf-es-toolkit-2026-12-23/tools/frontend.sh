#!/bin/zsh
# Serial frontend checks on the new tree. Usage: frontend.sh <scratch>
S=$1; cd $S/new/frontend; mkdir -p $S/fe; : > $S/fe/summary.txt
step() { name=$1; shift; start=$(date +%s); "$@" > $S/fe/$name.txt 2>&1; echo "$name exit $? $(( $(date +%s) - start ))s" | tee -a $S/fe/summary.txt; }
step npm-ci npm ci
step npm-ls npm ls es-toolkit recharts
step test npm test
step typecheck npm run typecheck
step lint npm run lint
step build npm run build
step test-browser npm run test:browser
