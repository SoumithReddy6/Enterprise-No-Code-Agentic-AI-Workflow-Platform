# DEF-08 final re-check evidence

[Scope](scope.txt) lists the six changed paths and the original result blob IDs. [Console](console.txt) records the serial M00 and M22 run. [Checks](checks.txt) separates these fresh results from checks of the submitted files. The marker is verified in JUnit without printing its value. The saved corrected summary and the fresh summary are identical.

## Reproduction

Use an empty scratch directory, a disposable Python environment with the project dependencies and no provider settings. Set `REPO` to the repository root and `PY` to the absolute Python executable. I used Python 3.14.6. The driver makes its Git commits only inside scratch copies.

```bash
head_id=df28be5a40640b30011e5eefb6d50698d9d3bf87
mkdir src refs data
git -C "$REPO" archive "$head_id" -- . ':(exclude)evals/results' | tar xf - -C src
git -C "$REPO" archive "$head_id" evals/results/def08-2026-12-29 evals/results/def08-recheck-2026-12-30 | tar xf - -C refs
export E="$PWD/refs/evals/results/def08-2026-12-29/review-fix"
export O="$PWD/refs/evals/results/def08-recheck-2026-12-30"
export DATA_DIR="$PWD/data" PYTHONDONTWRITEBYTECODE=1 GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1
unset PYTHONPATH DATABASE_URL RELAY_TEST_POSTGRES_URL MILESTONE_POSTGRES_URL
"$PY" -u "$E/mutants/mutants.py" "$PWD/src" "$PWD/work" "$PY" M00 M22-the-value-in-the-message
"$PY" "$REPO/evals/results/def08-recheck2-2026-12-31/check.py"
```
